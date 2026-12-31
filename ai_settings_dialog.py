"""Dialog for choosing the AI provider, API key and model, plus its background worker."""

from __future__ import annotations

from PySide6.QtCore import QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QStandardItem
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from llm_providers import (
    LLM_PROVIDER_PRESETS,
    ModelChoices,
    environment_api_key,
    fetch_model_choices,
    find_model_info,
    is_cloud_provider,
    normalise_llm_config,
    sends_data_off_network,
)
from llm_settings import load_llm_settings, save_llm_settings, store_api_key, stored_api_key


_active_workers: set[QThread] = set()


def start_worker(worker: QThread) -> QThread:
    """Start a thread and keep it alive until it finishes, whoever created it."""
    _active_workers.add(worker)
    worker.finished.connect(lambda: _active_workers.discard(worker))
    worker.start()
    return worker


def wait_for_workers(milliseconds: int) -> bool:
    """Give running threads a moment to end. Returns False if any is still busy."""
    return all([worker.wait(milliseconds) for worker in list(_active_workers)])


class ModelListWorker(QThread):
    done = Signal(object, object)  # llm config, ModelChoices

    def __init__(self, llm: dict, vram_mb=None):
        super().__init__()
        self.llm = llm
        self.vram_mb = vram_mb

    def run(self):
        self.done.emit(self.llm, fetch_model_choices(self.llm, self.vram_mb))


def fill_provider_combo(combo: QComboBox, strings, current: str) -> None:
    """Cloud providers first, then local servers, each under an unselectable heading."""
    combo.clear()
    for heading, cloud in ((strings("ai_group_cloud"), True), (strings("ai_group_local"), False)):
        item = QStandardItem(heading)
        item.setEnabled(False)
        combo.model().appendRow(item)
        for key, preset in LLM_PROVIDER_PRESETS.items():
            if is_cloud_provider(key) == cloud:
                combo.addItem(preset["label"], key)
    combo.setCurrentIndex(combo.findData(current))


def fill_model_combo(combo: QComboBox, strings, provider: str, choices: ModelChoices, current: str) -> str:
    """Show the offered models and return the selected one.

    The current choice is kept when it is available, or when the list could not
    be loaded. Otherwise the recommended model is selected.
    """
    models = list(choices.models)
    if current and current not in models and (choices.error or not models):
        models.insert(0, current)
    selected = current if current in models else choices.recommended or ""
    combo.clear()
    for model in models:
        info = find_model_info(provider, model)
        label = info.label if info else model
        tier = info.tier if info else "recommended" if model == choices.recommended else ""
        combo.addItem(f"{label}  ·  {strings('ai_tier_' + tier)}" if tier else label, model)
    combo.setCurrentIndex(combo.findData(selected))
    return selected


class AiSettingsDialog(QDialog):
    def __init__(self, parent: QWidget, strings, vram_mb=None, provider: str | None = None):
        super().__init__(parent)
        self.s = strings
        self.vram_mb = vram_mb
        self._loaded_key = ""
        self.setWindowTitle(self.s("ai_title"))
        self.setMinimumWidth(620)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)

        self.provider_combo = QComboBox()
        form.addRow(self.s("ai_provider"), self.provider_combo)

        self.privacy_label = QLabel()
        self.privacy_label.setWordWrap(True)
        form.addRow("", self.privacy_label)

        key_row = QHBoxLayout()
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.Password)
        self.key_edit.editingFinished.connect(self._key_edited)
        key_row.addWidget(self.key_edit, 1)
        self.get_key_btn = QPushButton(self.s("ai_get_key"))
        self.get_key_btn.setAutoDefault(False)
        self.get_key_btn.clicked.connect(self._open_key_page)
        key_row.addWidget(self.get_key_btn)
        form.addRow(self.s("ai_key"), key_row)

        model_row = QHBoxLayout()
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setInsertPolicy(QComboBox.NoInsert)
        self.model_combo.setToolTip(self.s("ai_model_tip"))
        self.model_combo.currentTextChanged.connect(self._describe_model)
        model_row.addWidget(self.model_combo, 1)
        self.test_btn = QPushButton(self.s("ai_test"))
        self.test_btn.setAutoDefault(False)
        self.test_btn.clicked.connect(self.refresh_models)
        model_row.addWidget(self.test_btn)
        form.addRow(self.s("model_lbl"), model_row)

        self.model_label = QLabel()
        self.model_label.setWordWrap(True)
        form.addRow("", self.model_label)

        self.url_edit = QLineEdit()
        self.url_edit.editingFinished.connect(self._url_edited)
        form.addRow(self.s("ai_url"), self.url_edit)

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText(self.s("ai_save"))
        buttons.button(QDialogButtonBox.Cancel).setText(self.s("ai_cancel"))
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        llm = load_llm_settings(provider)
        fill_provider_combo(self.provider_combo, self.s, llm["provider"])
        self.provider_combo.currentIndexChanged.connect(self._provider_changed)
        self._show_provider(llm)

    # ── State ────────────────────────────────────────────────────────────────

    def selected_model(self) -> str:
        """The model id: from the chosen row, or whatever name was typed."""
        text = self.model_combo.currentText().strip()
        index = self.model_combo.findText(text)
        return self.model_combo.itemData(index) if index >= 0 else text

    def current_config(self) -> dict:
        return normalise_llm_config({
            "provider": self.provider_combo.currentData(),
            "base_url": self.url_edit.text(),
            "api_key": self.key_edit.text(),
            "model": self.selected_model(),
        })

    def _show_provider(self, llm: dict):
        provider = llm["provider"]
        self.url_edit.setText(llm["base_url"])
        self._load_key()
        self.get_key_btn.setVisible(bool(LLM_PROVIDER_PRESETS[provider].get("key_url")))
        fill_model_combo(self.model_combo, self.s, provider, ModelChoices([], None), llm["model"])
        self._describe_model()
        self.refresh_models()

    def _load_key(self):
        provider = self.provider_combo.currentData()
        url = self.url_edit.text()
        self._loaded_key = stored_api_key(provider, url)
        self.key_edit.setText(self._loaded_key)
        base_url = self.current_config()["base_url"]
        if environment_api_key(provider, base_url):
            placeholder = self.s("ai_key_env", LLM_PROVIDER_PRESETS[provider]["api_key_env"])
        else:
            placeholder = self.s("ai_key_needed" if is_cloud_provider(provider) else "ai_key_optional")
        self.key_edit.setPlaceholderText(placeholder)
        self._describe_privacy()

    def _describe_privacy(self):
        llm = self.current_config()
        if not sends_data_off_network(llm):
            text = self.s("ai_private")
        else:
            text = self.s("ai_cloud_note", llm["label"])
            if llm["provider"] == "gemini":
                text += " " + self.s("ai_gemini_note")
        self.privacy_label.setText(text)

    def _describe_model(self, *_):
        info = find_model_info(self.provider_combo.currentData(), self.selected_model())
        self.model_label.setText(
            self.s("ai_cost", info.id, f"{info.input_price:g}", f"{info.output_price:g}", f"{info.estimated_cost():.3f}")
            if info else ""
        )

    # ── Events ───────────────────────────────────────────────────────────────

    def _provider_changed(self):
        provider = self.provider_combo.currentData()
        if provider:
            self._show_provider(load_llm_settings(provider))

    def _url_edited(self):
        if self.url_edit.isModified():
            self.url_edit.setModified(False)
            self._load_key()  # A key belongs to one address; never carry it to another.
            self.refresh_models()

    def _key_edited(self):
        if self.key_edit.isModified():
            self.key_edit.setModified(False)
            self.refresh_models()

    def _open_key_page(self):
        QDesktopServices.openUrl(QUrl(LLM_PROVIDER_PRESETS[self.provider_combo.currentData()]["key_url"]))

    def refresh_models(self):
        llm = self.current_config()
        self._pending = llm
        self.status_label.setText(self.s("ai_loading", llm["label"]))
        worker = ModelListWorker(llm, self.vram_mb)
        worker.done.connect(self._models_loaded)
        start_worker(worker)

    def _models_loaded(self, llm: dict, choices: ModelChoices):
        if llm is not self._pending:
            return  # The user has moved on to another provider or key.
        fill_model_combo(self.model_combo, self.s, llm["provider"], choices, self.selected_model())
        self._describe_model()
        if choices.error and is_cloud_provider(llm["provider"]) and not llm["api_key"]:
            self.status_label.setText(self.s("ai_enter_key"))
        elif choices.error:
            self.status_label.setText(self.s("ai_failed", choices.error))
        elif not choices.models:
            self.status_label.setText(self.s("ai_no_models"))
        else:
            self.status_label.setText(self.s("ai_connected", len(choices.models)))

    def _save(self):
        llm = self.current_config()
        key = self.key_edit.text().strip()
        if key != self._loaded_key and not store_api_key(llm["provider"], llm["base_url"], key):
            from PySide6.QtWidgets import QMessageBox

            QMessageBox.warning(self, self.s("ai_title"), self.s("ai_key_session"))
        save_llm_settings(llm)
        self.accept()
