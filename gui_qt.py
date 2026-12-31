"""Qt front-end for Invoice AI."""

from __future__ import annotations

import os
import sys
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from PySide6.QtCore import QEvent, QMimeData, QPoint, Qt, QThread, QTimer, QUrl, Signal
    from PySide6.QtGui import QBrush, QColor, QDesktopServices, QDrag, QImage, QPainter, QPen, QPixmap
    from PySide6.QtWidgets import (
        QAbstractItemView,
        QApplication,
        QCheckBox,
        QComboBox,
        QDialog,
        QFileDialog,
        QFormLayout,
        QFrame,
        QGridLayout,
        QGroupBox,
        QHBoxLayout,
        QHeaderView,
        QLabel,
        QLineEdit,
        QMainWindow,
        QMessageBox,
        QPushButton,
        QScrollArea,
        QSpinBox,
        QSplitter,
        QStatusBar,
        QTableWidget,
        QTableWidgetItem,
        QTabWidget,
        QTextEdit,
        QVBoxLayout,
        QWidget,
    )
except ModuleNotFoundError as exc:
    raise SystemExit(
        "PySide6 is not installed.\n\n"
        "Install/update dependencies from PowerShell:\n"
        "  .\\.venv\\Scripts\\Activate.ps1\n"
        "  python -m pip install -r requirements.txt\n\n"
        "Then run:\n"
        "  python gui_qt.py"
    ) from exc

from app_config import (
    APP_VERSION,
    ENUM_FIELDS_DATA,
    FIELD_TIPS,
    HEADER_SECTIONS_DEF,
    ITEM_COLS_DEF,
    RELEASE_NOTES_FILE,
    TAX_COLS_DEF,
    enum_display_to_code,
    get_enum_values,
    load_config,
    sanitise_amount,
    sanitise_pct,
    save_config,
    to_float,
    STRINGS,
)
from ai_settings_dialog import (
    AiSettingsDialog,
    ModelListWorker,
    fill_model_combo,
    fill_provider_combo,
    start_worker,
    wait_for_workers,
)
from batch_store import load_batch_queue, queue_has_missing_files, save_batch_queue
from llm_providers import is_cloud_provider, sends_data_off_network
from my_company import FIELDS as COMPANY_FIELDS, apply_my_company, load_my_company
from my_company_dialog import MyCompanyDialog
from llm_settings import load_llm_settings, migrate_plaintext_key, save_llm_settings
from output_naming import DEFAULT_OUTPUT_BLOCKS, OUTPUT_NAME_BLOCKS, build_output_filename


APP_DIR = Path(__file__).parent
PREVIEW_RENDER_SCALE = 1.35

STYLE = """
QMainWindow, QWidget {
    background: #17181b;
    color: #f5f7fa;
    font-family: "Segoe UI";
    font-size: 10pt;
}
QFrame#TopBar, QFrame#BottomBar, QToolBar {
    background: #111214;
    border: 0;
}
QLabel#Brand {
    color: #2dd4bf;
    font-size: 15pt;
    font-weight: 700;
}
QLabel#Hint {
    background: #262018;
    color: #f5f7fa;
    padding: 7px 10px;
    border: 1px solid #3f3f46;
}
QLabel#SectionTitle {
    color: #2dd4bf;
    font-weight: 700;
    padding-top: 4px;
}
QLineEdit, QComboBox, QTextEdit, QTableWidget {
    background: #24262b;
    color: #f5f7fa;
    border: 1px solid #3f3f46;
    selection-background-color: #0f766e;
    selection-color: #ffffff;
}
QLineEdit, QComboBox {
    min-height: 28px;
    padding: 4px 6px;
}
QLineEdit:focus, QComboBox:focus, QTextEdit:focus, QTableWidget:focus {
    border: 1px solid #2dd4bf;
}
QLineEdit[dropTarget="true"] {
    border: 2px solid #38bdf8;
    background: #12313f;
}
QPushButton {
    background: #2b2d31;
    color: #e5e7eb;
    border: 1px solid #3f3f46;
    padding: 7px 12px;
    font-weight: 700;
}
QPushButton:hover {
    background: #34363b;
}
QPushButton:disabled {
    background: #27272a;
    color: #94a3b8;
}
QPushButton[class="primary"] {
    background: #0f766e;
    color: #ffffff;
}
QPushButton[class="primary"]:hover {
    background: #115e59;
}
QPushButton[class="success"] {
    background: #166534;
    color: #ffffff;
}
QPushButton[class="success"]:hover {
    background: #14532d;
}
QPushButton[class="danger"] {
    background: #9f1239;
    color: #ffffff;
}
QPushButton[class="danger"]:hover {
    background: #881337;
}
QPushButton[class="warn"] {
    background: #92400e;
    color: #ffffff;
}
QPushButton[class="warn"]:hover {
    background: #78350f;
}
QPushButton[class="primary"]:disabled, QPushButton[class="success"]:disabled,
QPushButton[class="danger"]:disabled, QPushButton[class="warn"]:disabled {
    background: #27272a;
    color: #94a3b8;
}
QTabWidget::pane {
    border: 1px solid #3f3f46;
}
QTabBar::tab {
    background: #2b2d31;
    color: #cbd5e1;
    padding: 8px 14px;
    margin-right: 1px;
}
QTabBar::tab:selected {
    background: #0f766e;
    color: #ffffff;
}
QHeaderView::section {
    background: #111214;
    color: #2dd4bf;
    border: 0;
    padding: 6px;
    font-weight: 700;
}
QTableWidget {
    gridline-color: #3f3f46;
    alternate-background-color: #202124;
}
QScrollArea {
    border: 0;
}
QSplitter::handle {
    background: #3f3f46;
}
QStatusBar {
    background: #111214;
    color: #cbd5e1;
}
"""


def make_button(text: str, kind: str = "") -> QPushButton:
    btn = QPushButton(text)
    if kind:
        btn.setProperty("class", kind)
    btn.setCursor(Qt.PointingHandCursor)
    return btn


def show_copyable_error(parent: QWidget, title: str, message: str):
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.resize(760, 440)

    layout = QVBoxLayout(dialog)
    heading = QLabel(title)
    heading.setObjectName("SectionTitle")
    layout.addWidget(heading)

    details = QTextEdit()
    details.setReadOnly(True)
    details.setLineWrapMode(QTextEdit.NoWrap)
    details.setPlainText(message)
    layout.addWidget(details, 1)

    row = QHBoxLayout()
    row.addStretch(1)
    copy = make_button("Copy")
    copy.clicked.connect(lambda: QApplication.clipboard().setText(details.toPlainText()))
    close = make_button("Close", "primary")
    close.clicked.connect(dialog.accept)
    row.addWidget(copy)
    row.addWidget(close)
    layout.addLayout(row)

    dialog.exec()


class AutoOpenComboBox(QComboBox):
    """Combo box that opens the dropdown as soon as the user enters/clicks it."""

    def __init__(self):
        super().__init__()
        self._line_edit_filter_installed = False
        self._suppress_focus_open = False
        self._popup_visible = False
        self.view().installEventFilter(self)
        self.view().viewport().installEventFilter(self)

    def setEditable(self, editable: bool):
        super().setEditable(editable)
        if editable and self.lineEdit() and not self._line_edit_filter_installed:
            self.lineEdit().installEventFilter(self)
            self._line_edit_filter_installed = True

    def wheelEvent(self, event):
        # Scrolling the form must never change a value under the mouse pointer.
        event.ignore()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self._suppress_focus_open = False

    def mousePressEvent(self, event):
        if self._popup_visible or self.view().isVisible():
            self.hidePopup()
            self._suppress_focus_open = True
            event.accept()
            return
        super().mousePressEvent(event)
        self._open_soon()

    def eventFilter(self, obj, event):
        if obj in (self.view(), self.view().viewport()) and event.type() == QEvent.MouseButtonPress:
            global_pos = event.globalPosition().toPoint()
            local_pos = self.mapFromGlobal(global_pos)
            if self.rect().contains(local_pos):
                self.hidePopup()
                self._suppress_focus_open = True
                return True
        if obj is self.lineEdit():
            if event.type() == QEvent.FocusIn:
                self._suppress_focus_open = False
            elif event.type() == QEvent.MouseButtonPress:
                if self._popup_visible or self.view().isVisible():
                    self.hidePopup()
                    self._suppress_focus_open = True
                    return True
                self._open_soon()
        return super().eventFilter(obj, event)

    def showPopup(self):
        self._popup_visible = True
        super().showPopup()

    def hidePopup(self):
        super().hidePopup()
        self._popup_visible = False

    def _open_soon(self):
        if self.isEnabled():
            QTimer.singleShot(0, self._show_if_closed)

    def _show_if_closed(self):
        if self.isEnabled() and not self._popup_visible and not self.view().isVisible():
            self.showPopup()


class PreviewLabel(QLabel):
    """PDF preview image with draggable text boxes from pdfplumber words."""

    def __init__(self, text: str = ""):
        super().__init__(text)
        self.words: list[dict] = []
        self.word_rects: list[tuple[dict, tuple[float, float, float, float]]] = []
        self.drag_start = QPoint()
        self.overlay_offset = QPoint(0, 0)
        self.hover_index = -1
        self.drag_index = -1
        self.show_boxes = True
        self.setMouseTracking(True)

    def set_word_boxes(self, words: list[dict] | None, page_size: tuple[float, float] | None, display_size):
        self.words = words or []
        self.word_rects = []
        if not self.words or not page_size:
            return
        page_w, page_h = page_size
        if not page_w or not page_h:
            return
        sx = display_size.width() / page_w
        sy = display_size.height() / page_h
        for word in self.words:
            try:
                rect = (
                    float(word["x0"]) * sx,
                    float(word["top"]) * sy,
                    float(word["x1"]) * sx,
                    float(word["bottom"]) * sy,
                )
            except (KeyError, TypeError, ValueError):
                continue
            self.word_rects.append((word, rect))
        self.update()

    def set_show_boxes(self, show: bool):
        self.show_boxes = show
        self.update()

    def set_overlay_offset(self, x: int, y: int):
        self.overlay_offset = QPoint(int(x), int(y))
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.show_boxes or not self.word_rects or not self.pixmap():
            return
        offset = self._pixmap_offset() + self.overlay_offset
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, False)
        for index, (_word, rect) in enumerate(self.word_rects):
            x0, y0, x1, y1 = rect
            if index == self.drag_index:
                pen = QPen(QColor(56, 189, 248, 245), 3)
                fill = QColor(56, 189, 248, 70)
            elif index == self.hover_index:
                pen = QPen(QColor(250, 204, 21, 235), 2)
                fill = QColor(250, 204, 21, 55)
            else:
                pen = QPen(QColor(45, 212, 191, 185), 1)
                fill = QColor(45, 212, 191, 22)
            painter.setPen(pen)
            painter.setBrush(fill)
            painter.drawRect(
                int(offset.x() + x0),
                int(offset.y() + y0),
                max(1, int(x1 - x0)),
                max(1, int(y1 - y0)),
            )
        painter.end()

    def mouseMoveEvent(self, event):
        if not event.buttons() & Qt.LeftButton:
            self._set_hover_at(event.position().toPoint())
            return super().mouseMoveEvent(event)
        if (event.position().toPoint() - self.drag_start).manhattanLength() < 6:
            return
        index = self._word_index_at(self.drag_start)
        text = self._text_for_index_or_line(index, self.drag_start)
        if not text:
            return super().mouseMoveEvent(event)
        self.drag_index = index
        self.hover_index = index
        self.update()
        mime = QMimeData()
        mime.setText(text)
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.CopyAction)
        self.drag_index = -1
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag_start = event.position().toPoint()
            self._set_hover_at(self.drag_start)
        super().mousePressEvent(event)

    def leaveEvent(self, event):
        self.hover_index = -1
        self.update()
        super().leaveEvent(event)

    def _pixmap_offset(self) -> QPoint:
        pix = self.pixmap()
        if not pix:
            return QPoint(0, 0)
        display_size = self._pixmap_display_size()
        x = 0
        y = 0
        if self.alignment() & Qt.AlignHCenter:
            x = max(0, (self.width() - display_size.width()) // 2)
        elif self.alignment() & Qt.AlignRight:
            x = max(0, self.width() - display_size.width())
        if self.alignment() & Qt.AlignVCenter:
            y = max(0, (self.height() - display_size.height()) // 2)
        elif self.alignment() & Qt.AlignBottom:
            y = max(0, self.height() - display_size.height())
        return QPoint(x, y)

    def _pixmap_display_size(self):
        pix = self.pixmap()
        if not pix:
            return self.size()
        dpr = pix.devicePixelRatio() or 1.0
        return pix.size() / dpr

    def _point_on_pixmap(self, point: QPoint) -> tuple[float, float]:
        offset = self._pixmap_offset()
        offset += self.overlay_offset
        return point.x() - offset.x(), point.y() - offset.y()

    def _word_index_at(self, point: QPoint) -> int:
        x, y = self._point_on_pixmap(point)
        for index, (_word, rect) in enumerate(self.word_rects):
            x0, y0, x1, y1 = rect
            if x0 - 3 <= x <= x1 + 3 and y0 - 3 <= y <= y1 + 3:
                return index
        return -1

    def _set_hover_at(self, point: QPoint):
        index = self._word_index_at(point)
        if index != self.hover_index:
            self.hover_index = index
            self.update()

    def _text_for_index_or_line(self, index: int, point: QPoint) -> str:
        if index >= 0:
            return str(self.word_rects[index][0].get("text", "")).strip()
        x, y = self._point_on_pixmap(point)
        line_words = []
        for word, rect in self.word_rects:
            x0, y0, x1, y1 = rect
            if y0 - 4 <= y <= y1 + 4:
                line_words.append((x0, word))
        line_words.sort(key=lambda item: item[0])
        return " ".join(str(word.get("text", "")).strip() for _x, word in line_words if word.get("text"))


class DropTableWidget(QTableWidget):
    """Table widget that accepts text dropped from the PDF preview."""

    def __init__(self, *args):
        super().__init__(*args)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DropOnly)

    def dragEnterEvent(self, event):
        if event.mimeData().hasText():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasText():
            index = self.indexAt(event.position().toPoint())
            if index.isValid():
                self.setCurrentCell(index.row(), index.column())
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if not event.mimeData().hasText():
            return super().dropEvent(event)
        index = self.indexAt(event.position().toPoint())
        if not index.isValid():
            return
        row, col = index.row(), index.column()
        item = self.item(row, col)
        if item is None:
            item = QTableWidgetItem("")
            self.setItem(row, col, item)
        if item.flags() & Qt.ItemIsEditable:
            item.setText(event.mimeData().text().strip())
            self.setCurrentCell(row, col)
        event.acceptProposedAction()


class DropLineEdit(QLineEdit):
    """Line edit with a visible highlight while PDF text is dragged over it."""

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        if event.mimeData().hasText():
            self._set_drop_highlight(True)
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragLeaveEvent(self, event):
        self._set_drop_highlight(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasText():
            self.setText(event.mimeData().text().strip())
            self._set_drop_highlight(False)
            event.acceptProposedAction()
        else:
            super().dropEvent(event)

    def _set_drop_highlight(self, active: bool):
        self.setProperty("dropTarget", active)
        self.style().unpolish(self)
        self.style().polish(self)


class ExtractWorker(QThread):
    status = Signal(str)
    done = Signal(str, dict)  # path, extracted data
    failed = Signal(str, str)  # path, message

    def __init__(self, path: str, llm_config: dict):
        super().__init__()
        self.path = path
        self.llm_config = llm_config

    def run(self):
        try:
            from extractor import extract_invoice, load_corrections

            n = len(load_corrections())
            self.status.emit(
                f"Running {self.llm_config['label']} / {self.llm_config['model']} with {n} reviewed example(s)..."
            )
            self.done.emit(self.path, extract_invoice(self.path, self.llm_config, load_my_company()))
        except Exception as exc:
            self.failed.emit(self.path, f"{exc}\n\n--- Technical details ---\n{traceback.format_exc()}")


class GpuWorker(QThread):
    done = Signal(dict)

    def run(self):
        try:
            from extractor import detect_gpu

            self.done.emit(detect_gpu())
        except Exception:
            self.done.emit({})


class UpdateCheckWorker(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, current_version: str, repo: str):
        super().__init__()
        self.current_version = current_version
        self.repo = repo

    def run(self):
        try:
            from updater import check_for_update

            self.done.emit(check_for_update(self.current_version, self.repo))
        except Exception:
            self.failed.emit(traceback.format_exc())


class UpdateDownloadWorker(QThread):
    done = Signal(str)
    failed = Signal(str)

    def __init__(self, asset):
        super().__init__()
        self.asset = asset

    def run(self):
        try:
            from updater import download_asset

            self.done.emit(str(download_asset(self.asset)))
        except Exception:
            self.failed.emit(traceback.format_exc())


class InvoiceQtApp(QMainWindow):
    def __init__(self, preload: str | None = None):
        super().__init__()
        from updater import DEFAULT_RELEASE_REPO

        cfg = load_config()
        self.lang = cfg.get("lang", "en")
        migrate_plaintext_key()
        self.llm_config = load_llm_settings()
        self.update_config = dict(cfg.get("updates", {}))
        self.update_repo = self.update_config.get("repo") or DEFAULT_RELEASE_REPO
        self.invoice_path = preload or ""
        self.batch_items: list[dict] = []
        self.current_batch_index = -1
        saved_blocks = cfg.get("output_blocks") or DEFAULT_OUTPUT_BLOCKS
        allowed_blocks = {key for key, _label in OUTPUT_NAME_BLOCKS}
        self.output_blocks = [block for block in saved_blocks if block in allowed_blocks] or list(DEFAULT_OUTPUT_BLOCKS)
        self.output_dir = cfg.get("output_dir", "")
        self._refreshing_batch_table = False
        self.overlay_dx = int(cfg.get("overlay_dx", 0) or 0)
        self.overlay_dy = int(cfg.get("overlay_dy", 0) or 0)
        self.gpu_info = None
        self._loading_form = False
        self._batch_save_timer = QTimer(self)
        self._batch_save_timer.setSingleShot(True)
        self._batch_save_timer.setInterval(800)
        self._batch_save_timer.timeout.connect(self._save_batch_queue)
        self.raw_text = ""
        self.extracted: dict = {}
        self.page_images: list[QPixmap] = []
        self.page_words: list[list[dict] | None] = []
        self.page_sizes: list[tuple[float, float] | None] = []
        self.current_page = 0
        self.zoom = 1.0
        self.ubl_xml = ""
        self.fields: dict[str, QLineEdit | QComboBox] = {}
        self.tax_rows: list[dict] = []
        self.item_rows: list[dict] = []
        self.worker: ExtractWorker | None = None
        self.update_worker: UpdateCheckWorker | None = None
        self.update_download_worker: UpdateDownloadWorker | None = None
        self.update_info = None
        self.update_timer: QTimer | None = None

        self.setWindowTitle(f"Invoice AI v{APP_VERSION} - Qt")
        self.resize(1560, 900)
        self.setMinimumSize(1100, 680)
        self._build_ui()
        self._refresh_actions()
        self._refresh_training_count()
        if preload:
            self.path_edit.setText(preload)
            self._load_preview(preload)
        self._restore_batch_queue(open_current=not preload)
        QTimer.singleShot(50, self._startup_checks)

    def s(self, key: str, *args):
        val = STRINGS.get(self.lang, STRINGS["en"]).get(key, STRINGS["en"].get(key, key))
        return val.format(*args) if args else val

    def _build_ui(self):
        root = QWidget()
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        self.setCentralWidget(root)

        root_layout.addWidget(self._build_topbar())
        self.hint_label = QLabel(self.s("hint_start"))
        self.hint_label.setObjectName("Hint")
        self.hint_label.setWordWrap(True)
        root_layout.addWidget(self.hint_label)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_preview_panel())
        splitter.addWidget(self._build_tabs())
        splitter.setSizes([560, 1000])
        root_layout.addWidget(splitter, 1)

        root_layout.addWidget(self._build_bottombar())
        status = QStatusBar()
        self.setStatusBar(status)
        self.status_label = QLabel(self.s("status_start"))
        status.addWidget(self.status_label, 1)
        self.gpu_label = QLabel("")
        status.addPermanentWidget(self.gpu_label)
        self.training_label = QLabel("")
        status.addPermanentWidget(self.training_label)

    def _startup_checks(self):
        worker = GpuWorker()
        worker.done.connect(self._gpu_detected)
        start_worker(worker)
        if is_cloud_provider(self.llm_config["provider"]):
            self._refresh_models()  # Local models wait for _gpu_detected: the suggestion needs it.
        self._start_update_service()

    def _start_update_service(self):
        if self.update_config.get("enabled", True) is False:
            return
        QTimer.singleShot(6000, lambda: self._check_for_updates(manual=False))
        self.update_timer = QTimer(self)
        self.update_timer.setInterval(6 * 60 * 60 * 1000)
        self.update_timer.timeout.connect(lambda: self._check_for_updates(manual=False))
        self.update_timer.start()

    def _provider_changed(self):
        provider = self.provider_combo.currentData()
        if not provider or provider == self.llm_config["provider"]:
            return
        llm = load_llm_settings(provider)
        if is_cloud_provider(provider) and not llm["api_key"]:
            self._open_ai_settings(provider)  # Cancelling keeps the working provider.
            return
        save_llm_settings(llm)
        self._apply_llm_config(llm)

    def _model_changed(self):
        model = self.model_combo.currentData()
        if model and model != self.llm_config["model"]:
            self.llm_config["model"] = model
            save_llm_settings(self.llm_config)

    def _open_ai_settings(self, provider: str | None = None):
        dialog = AiSettingsDialog(self, self.s, (self.gpu_info or {}).get("vram_mb"), provider)
        dialog.exec()
        dialog.deleteLater()
        self._apply_llm_config(load_llm_settings())

    def _open_my_company(self):
        company = load_my_company()
        if not company and self.extracted:
            # Start from the buyer on the current invoice, for the user to check.
            data = self._collect_all()
            company = {key: data.get(f"buyer_{key}") for key in COMPANY_FIELDS}
        dialog = MyCompanyDialog(self, self.s, company)
        saved = dialog.exec()
        dialog.deleteLater()
        if saved and self.extracted and self.raw_text:
            from evidence import supplier_vat_from_footer

            data = self._collect_all()
            before = dict(data)
            apply_my_company(data, self.raw_text, load_my_company(), supplier_vat_from_footer(self.raw_text))
            if data != before:
                self.extracted = data
                self._populate_form()
                self._mark_dirty()

    def _apply_llm_config(self, llm: dict):
        self.llm_config = llm
        self.provider_combo.blockSignals(True)
        self.provider_combo.setCurrentIndex(self.provider_combo.findData(llm["provider"]))
        self.provider_combo.blockSignals(False)
        self._refresh_models()

    def _build_topbar(self):
        bar = QFrame()
        bar.setObjectName("TopBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)

        brand = QLabel("Invoice AI")
        brand.setObjectName("Brand")
        layout.addWidget(brand)
        version = QLabel(f"v{APP_VERSION}")
        version.setToolTip("Application version")
        layout.addWidget(version)

        self.path_edit = QLineEdit(self.invoice_path)
        self.path_edit.setMinimumWidth(140)
        self.path_edit.setPlaceholderText("Choose an invoice PDF or image...")
        layout.addWidget(self.path_edit, 2)

        browse = make_button(self.s("browse"))
        browse.clicked.connect(self._browse_file)
        layout.addWidget(browse)

        self.extract_btn = make_button(self.s("extract"), "success")
        self.extract_btn.clicked.connect(self._run_extraction)
        layout.addWidget(self.extract_btn)

        layout.addWidget(QLabel(self.s("ai_lbl")))
        self.provider_combo = AutoOpenComboBox()
        fill_provider_combo(self.provider_combo, self.s, self.llm_config["provider"])
        self.provider_combo.currentIndexChanged.connect(self._provider_changed)
        layout.addWidget(self.provider_combo)

        self.model_combo = AutoOpenComboBox()
        self.model_combo.addItem(self.llm_config["model"], self.llm_config["model"])
        self.model_combo.setMinimumWidth(230)
        self.model_combo.currentIndexChanged.connect(self._model_changed)
        layout.addWidget(self.model_combo)

        settings = make_button(self.s("ai_settings"))
        settings.clicked.connect(lambda: self._open_ai_settings())
        layout.addWidget(settings)

        notes = make_button("Notes")
        notes.clicked.connect(self._show_release_notes)
        layout.addWidget(notes)

        updates = make_button("Update")
        updates.setToolTip("Check GitHub Releases for a newer installer.")
        updates.clicked.connect(lambda: self._check_for_updates(manual=True))
        layout.addWidget(updates)

        for code in ("en", "nl"):
            btn = make_button(code.upper(), "primary" if code == self.lang else "")
            btn.clicked.connect(lambda checked=False, c=code: self._switch_lang(c))
            layout.addWidget(btn)
        return bar

    def _build_preview_panel(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(8, 8, 8, 8)
        top = QHBoxLayout()
        top.addWidget(QLabel(self.s("preview_title")))
        top.addStretch(1)
        self.prev_btn = make_button(self.s("prev_page"))
        self.prev_btn.clicked.connect(self._prev_page)
        self.page_label = QLabel("")
        self.next_btn = make_button(self.s("next_page"))
        self.next_btn.clicked.connect(self._next_page)
        top.addWidget(self.prev_btn)
        top.addWidget(self.page_label)
        top.addWidget(self.next_btn)
        layout.addLayout(top)

        zoom_row = QHBoxLayout()
        zoom_row.addWidget(QLabel(self.s("zoom_lbl")))
        self.zoom_combo = AutoOpenComboBox()
        for label, value in (("50%", 0.5), ("75%", 0.75), ("100%", 1.0), ("150%", 1.5), ("200%", 2.0)):
            self.zoom_combo.addItem(label, value)
        self.zoom_combo.setCurrentIndex(2)
        self.zoom_combo.currentIndexChanged.connect(self._set_zoom_from_combo)
        zoom_row.addWidget(self.zoom_combo)
        self.highlight_check = QCheckBox(self.s("highlight_lbl"))
        self.highlight_check.setChecked(True)
        self.highlight_check.stateChanged.connect(lambda _state: self.preview.set_show_boxes(self.highlight_check.isChecked()))
        zoom_row.addWidget(self.highlight_check)

        zoom_row.addWidget(QLabel("Box X:"))
        self.overlay_x_spin = QSpinBox()
        self.overlay_x_spin.setRange(-80, 80)
        self.overlay_x_spin.setValue(self.overlay_dx)
        self.overlay_x_spin.setToolTip("Move PDF text boxes left/right in preview pixels.")
        self.overlay_x_spin.valueChanged.connect(self._overlay_offset_changed)
        zoom_row.addWidget(self.overlay_x_spin)

        zoom_row.addWidget(QLabel("Y:"))
        self.overlay_y_spin = QSpinBox()
        self.overlay_y_spin.setRange(-80, 80)
        self.overlay_y_spin.setValue(self.overlay_dy)
        self.overlay_y_spin.setToolTip("Move PDF text boxes up/down in preview pixels.")
        self.overlay_y_spin.valueChanged.connect(self._overlay_offset_changed)
        zoom_row.addWidget(self.overlay_y_spin)

        reset_boxes = make_button("Reset")
        reset_boxes.setToolTip("Reset PDF text-box alignment offset.")
        reset_boxes.clicked.connect(self._reset_overlay_offset)
        zoom_row.addWidget(reset_boxes)
        zoom_row.addStretch(1)
        layout.addLayout(zoom_row)

        self.preview = PreviewLabel("Open an invoice to see a preview here")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setToolTip("Drag boxed PDF text into a field or table cell.")
        self.preview.setStyleSheet("background:#303033; color:#cbd5e1;")
        self.preview.adjustSize()
        scroll = QScrollArea()
        scroll.setAlignment(Qt.AlignCenter)
        scroll.setWidget(self.preview)  # Not resizable: the page keeps its size and scrolls.
        layout.addWidget(scroll, 1)
        return panel

    def _build_tabs(self):
        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.details_tab = self._build_details_tab()
        self.tax_tab = self._build_tax_tab()
        self.items_tab = self._build_items_tab()
        self.checks_tab = self._build_checks_tab()
        self.ubl_tab = self._build_ubl_tab()
        self.batch_tab = self._build_batch_tab()
        self.training_tab = self._build_training_tab()
        self.tabs.addTab(self.details_tab, self.s("tab_details").strip())
        self.tabs.addTab(self.tax_tab, self.s("tab_tax").strip())
        self.tabs.addTab(self.items_tab, self.s("tab_items").strip())
        self.tabs.addTab(self.checks_tab, self.s("tab_checks").strip())
        self.tabs.addTab(self.ubl_tab, self.s("tab_ubl").strip())
        self.tabs.addTab(self.batch_tab, "Batch")
        self.tabs.addTab(self.training_tab, self.s("tab_training").strip())
        return self.tabs

    def _build_details_tab(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        grid = QGridLayout(body)
        grid.setContentsMargins(14, 12, 14, 12)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(10)
        col = row = 0
        for section_key, fields in HEADER_SECTIONS_DEF:
            group = QGroupBox(self.s("sections")[section_key])
            form = QFormLayout(group)
            form.setLabelAlignment(Qt.AlignRight)
            for key, san_fn, mandatory in fields:
                if key in ENUM_FIELDS_DATA:
                    widget = AutoOpenComboBox()
                    values, tip = get_enum_values(key, self.lang)
                    widget.addItems(values)
                    widget.setEditable(True)
                    if key == "zero_vat_reason":
                        widget.setCurrentText("")
                    widget.setToolTip(tip)
                else:
                    widget = DropLineEdit()
                    widget.setToolTip(FIELD_TIPS.get(key, ""))
                    if san_fn:
                        widget.editingFinished.connect(lambda w=widget, f=san_fn: w.setText(f(w.text())))
                if isinstance(widget, QComboBox) and widget.lineEdit():
                    widget.lineEdit().setAcceptDrops(True)
                widget.setObjectName(key)
                widget.textChanged.connect(self._mark_dirty) if isinstance(widget, QLineEdit) else widget.currentTextChanged.connect(self._mark_dirty)
                self.fields[key] = widget
                label = ("* " if mandatory else "") + self.s("fields")[key]
                form.addRow(label, widget)
            grid.addWidget(group, row, col)
            col += 1
            if col >= 2:
                col = 0
                row += 1
        scroll.setWidget(body)
        return scroll

    def _build_tax_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.addWidget(QLabel(self.s("info_tax")))
        row = QHBoxLayout()
        row.addStretch(1)
        add = make_button(self.s("add_tax"))
        add.clicked.connect(self._add_tax_row)
        delete = make_button(self.s("del_tax"), "danger")
        delete.clicked.connect(self._delete_tax_row)
        row.addWidget(add)
        row.addWidget(delete)
        layout.addLayout(row)
        self.tax_table = DropTableWidget(0, len(TAX_COLS_DEF))
        self.tax_table.setHorizontalHeaderLabels([self.s("tax_cols")[c[0]] for c in TAX_COLS_DEF])
        self.tax_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tax_table.itemChanged.connect(self._tax_item_changed)
        layout.addWidget(self.tax_table, 1)
        return tab

    def _build_items_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.addWidget(QLabel(self.s("info_items")))
        row = QHBoxLayout()
        row.addStretch(1)
        add = make_button(self.s("add_item"))
        add.clicked.connect(self._add_item_row)
        delete = make_button(self.s("del_item"), "danger")
        delete.clicked.connect(self._delete_item_row)
        row.addWidget(add)
        row.addWidget(delete)
        layout.addLayout(row)
        self.items_table = DropTableWidget(0, len(ITEM_COLS_DEF))
        self.items_table.setHorizontalHeaderLabels([self.s("item_cols")[c[0]] for c in ITEM_COLS_DEF])
        self.items_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.items_table.horizontalHeader().setStretchLastSection(True)
        self.items_table.itemChanged.connect(self._item_changed)
        layout.addWidget(self.items_table, 1)
        return tab

    def _build_checks_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        top = QHBoxLayout()
        top.addWidget(QLabel(self.s("checks_hint")))
        top.addStretch(1)
        run = make_button(self.s("run_checks_btn"), "success")
        run.clicked.connect(self._run_checks)
        top.addWidget(run)
        layout.addLayout(top)
        self.checks_table = QTableWidget(0, 3)
        self.checks_table.setHorizontalHeaderLabels(["Check", "Status", "Detail"])
        self.checks_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.checks_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        layout.addWidget(self.checks_table, 1)
        return tab

    def _build_ubl_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.addWidget(QLabel(self.s("info_ubl")))
        self.ubl_text = QTextEdit()
        self.ubl_text.setReadOnly(True)
        self.ubl_text.setLineWrapMode(QTextEdit.NoWrap)
        layout.addWidget(self.ubl_text, 1)
        return tab

    def _build_batch_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.addWidget(QLabel("Select multiple invoices, review each one, then save UBL files with a consistent output name."))

        actions = QHBoxLayout()
        add = make_button("Add PDFs", "primary")
        add.clicked.connect(self._browse_file)
        remove = make_button("Remove", "danger")
        remove.clicked.connect(self._remove_current_batch_item)
        self.batch_prev_btn = make_button("Previous")
        self.batch_prev_btn.clicked.connect(self._previous_batch_item)
        self.batch_next_btn = make_button("Next")
        self.batch_next_btn.clicked.connect(self._next_batch_item)
        self.batch_save_next_btn = make_button("Save UBL & Next", "success")
        self.batch_save_next_btn.clicked.connect(lambda: self._save_current_ubl_to_output_dir(advance=True))
        for button in (add, remove, self.batch_prev_btn, self.batch_next_btn, self.batch_save_next_btn):
            actions.addWidget(button)
        actions.addStretch(1)
        layout.addLayout(actions)

        folder_row = QHBoxLayout()
        folder_row.addWidget(QLabel("Output folder:"))
        self.output_dir_edit = QLineEdit(self.output_dir)
        self.output_dir_edit.setPlaceholderText("Defaults to the source invoice folder")
        self.output_dir_edit.editingFinished.connect(self._output_dir_changed)
        folder_row.addWidget(self.output_dir_edit, 1)
        choose_folder = make_button("Choose")
        choose_folder.clicked.connect(self._choose_output_dir)
        folder_row.addWidget(choose_folder)
        layout.addLayout(folder_row)

        blocks_row = QHBoxLayout()
        blocks_row.addWidget(QLabel("Output name:"))
        self.output_block_checks: dict[str, QCheckBox] = {}
        for key, label in OUTPUT_NAME_BLOCKS:
            check = QCheckBox(label)
            check.setChecked(key in self.output_blocks)
            check.stateChanged.connect(self._output_blocks_changed)
            self.output_block_checks[key] = check
            blocks_row.addWidget(check)
        blocks_row.addStretch(1)
        layout.addLayout(blocks_row)

        self.batch_table = QTableWidget(0, 4)
        self.batch_table.setHorizontalHeaderLabels(["#", "File", "Status", "Output name"])
        self.batch_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.batch_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.batch_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.batch_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.batch_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.batch_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.batch_table.itemSelectionChanged.connect(self._batch_selection_changed)
        layout.addWidget(self.batch_table, 1)
        self._refresh_batch_table()
        return tab

    def _build_training_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.addWidget(QLabel(self.s("training_info")))
        actions = QHBoxLayout()
        actions.addStretch(1)
        refresh = make_button(self.s("training_refresh"))
        refresh.clicked.connect(self._refresh_training_list)
        delete = make_button(self.s("training_delete"), "danger")
        delete.clicked.connect(self._delete_training_entry)
        clean = make_button(self.s("training_clean"), "warn")
        clean.clicked.connect(self._clean_training_entries)
        actions.addWidget(refresh)
        actions.addWidget(delete)
        actions.addWidget(clean)
        layout.addLayout(actions)
        self.training_table = QTableWidget(0, 6)
        self.training_table.setHorizontalHeaderLabels(["#", "Supplier", "Invoice #", "Date", "Total", "Lines"])
        self.training_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.training_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        layout.addWidget(self.training_table, 1)
        self._refresh_training_list()
        return tab

    def _build_bottombar(self):
        bar = QFrame()
        bar.setObjectName("BottomBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(12, 8, 12, 8)
        self.save_training_btn = make_button(self.s("save_training"))
        self.save_training_btn.clicked.connect(self._save_training)
        self.run_checks_btn = make_button(self.s("run_checks"))
        self.run_checks_btn.clicked.connect(self._run_checks)
        self.generate_btn = make_button(self.s("generate_ubl"), "success")
        self.generate_btn.clicked.connect(self._generate_ubl)
        self.save_ubl_btn = make_button(self.s("save_ubl"), "primary")
        self.save_ubl_btn.clicked.connect(self._save_ubl_as)
        for button in (self.save_training_btn, self.run_checks_btn, self.generate_btn, self.save_ubl_btn):
            layout.addWidget(button)
        layout.addStretch(1)
        layout.addWidget(QLabel(self.s("footer")))
        company = make_button(self.s("company_title"))
        company.setToolTip(self.s("company_info"))
        company.clicked.connect(self._open_my_company)
        layout.addWidget(company)
        return bar

    def _set_status(self, text: str):
        self.status_label.setText(text)

    def _set_hint(self, key: str):
        self.hint_label.setText(self.s(key))

    def _show_release_notes(self):
        text = RELEASE_NOTES_FILE.read_text(encoding="utf-8") if RELEASE_NOTES_FILE.exists() else "No release notes found."
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Invoice AI v{APP_VERSION} - Release notes")
        dialog.resize(820, 620)

        layout = QVBoxLayout(dialog)
        title = QLabel(f"Invoice AI v{APP_VERSION}")
        title.setObjectName("SectionTitle")
        layout.addWidget(title)

        notes = QTextEdit()
        notes.setReadOnly(True)
        notes.setLineWrapMode(QTextEdit.WidgetWidth)
        try:
            notes.setMarkdown(text)
        except Exception:
            notes.setPlainText(text)
        layout.addWidget(notes, 1)

        row = QHBoxLayout()
        row.addStretch(1)
        copy = make_button("Copy")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(text))
        close = make_button("Close", "primary")
        close.clicked.connect(dialog.accept)
        row.addWidget(copy)
        row.addWidget(close)
        layout.addLayout(row)
        dialog.exec()

    def _updates_config(self) -> dict:
        return dict(load_config().get("updates", {}))

    def _save_updates_config(self, update: dict):
        config = self._updates_config()
        config.update(update)
        self.update_config = config
        save_config({"updates": config})

    def _should_auto_check_for_updates(self) -> bool:
        config = self._updates_config()
        if config.get("enabled", True) is False:
            return False
        last = str(config.get("last_check_utc") or "")
        if not last:
            return True
        try:
            checked_at = datetime.fromisoformat(last.replace("Z", "+00:00"))
        except ValueError:
            return True
        return datetime.now(timezone.utc) - checked_at.astimezone(timezone.utc) >= timedelta(hours=6)

    def _mark_update_checked(self):
        self._save_updates_config({"last_check_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")})

    def _check_for_updates(self, manual: bool = False):
        if self.update_worker and self.update_worker.isRunning():
            if manual:
                self._set_status("Already checking for updates...")
            return
        if not manual and not self._should_auto_check_for_updates():
            return

        if manual:
            self._set_status(f"Checking GitHub Releases for updates in {self.update_repo}...")
        self.update_worker = UpdateCheckWorker(APP_VERSION, self.update_repo)
        self.update_worker.done.connect(lambda update, is_manual=manual: self._on_update_check_done(update, is_manual))
        self.update_worker.failed.connect(lambda error, is_manual=manual: self._on_update_check_failed(error, is_manual))
        self.update_worker.finished.connect(lambda: setattr(self, "update_worker", None))
        start_worker(self.update_worker)

    def _on_update_check_done(self, update, manual: bool):
        self._mark_update_checked()
        if not update:
            if manual:
                QMessageBox.information(self, "Update check", f"Invoice AI v{APP_VERSION} is up to date.")
            self._set_status(f"Invoice AI v{APP_VERSION} is up to date.")
            return

        skipped = self._updates_config().get("skipped_version")
        if not manual and skipped == update.version:
            self._set_status(f"Invoice AI v{update.version} is available and currently skipped.")
            return
        self.update_info = update
        self._prompt_for_update(update)

    def _on_update_check_failed(self, error: str, manual: bool):
        self._mark_update_checked()
        if manual:
            show_copyable_error(self, "Update check failed", error)
        else:
            self._set_status("Could not check for updates. Will try again later.")

    def _prompt_for_update(self, update):
        message = QMessageBox(self)
        message.setWindowTitle("Update available")
        message.setText(f"Invoice AI v{update.version} is available.")
        asset_text = (
            f"Installer: {update.asset.name}" if update.asset
            else update.verification_error or "No installer matched this platform. Open the release page instead."
        )
        notes = update.notes.strip()
        if len(notes) > 900:
            notes = notes[:900].rstrip() + "\n..."
        message.setInformativeText(f"{asset_text}\n\n{notes}" if notes else asset_text)

        download_button = message.addButton("Download", QMessageBox.AcceptRole) if update.asset else None
        release_button = message.addButton("Release page", QMessageBox.ActionRole)
        skip_button = message.addButton("Skip this version", QMessageBox.DestructiveRole)
        later_button = message.addButton("Later", QMessageBox.RejectRole)
        message.setDefaultButton(download_button or release_button)
        message.exec()
        clicked = message.clickedButton()

        if clicked == download_button and update.asset:
            self._download_update(update.asset)
        elif clicked == release_button:
            QDesktopServices.openUrl(QUrl(update.release_url))
        elif clicked == skip_button:
            self._save_updates_config({"skipped_version": update.version})
            self._set_status(f"Skipped Invoice AI v{update.version}.")
        elif clicked == later_button:
            self._set_status(f"Invoice AI v{update.version} is available.")

    def _download_update(self, asset):
        if self.update_download_worker and self.update_download_worker.isRunning():
            self._set_status("Update download is already running...")
            return
        self._set_status(f"Downloading update installer: {asset.name}")
        self.update_download_worker = UpdateDownloadWorker(asset)
        self.update_download_worker.done.connect(self._on_update_download_done)
        self.update_download_worker.failed.connect(lambda error: show_copyable_error(self, "Update download failed", error))
        self.update_download_worker.finished.connect(lambda: setattr(self, "update_download_worker", None))
        start_worker(self.update_download_worker)

    def _on_update_download_done(self, path: str):
        self._set_status(f"Downloaded update installer: {path}")
        if QMessageBox.question(
            self,
            "Open installer",
            "The update installer has downloaded. Open it now?\n\nSave your work first; the installer may ask you to close Invoice AI.",
        ) == QMessageBox.Yes:
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
                show_copyable_error(self, "Open installer failed", f"Could not open installer:\n{path}")

    def _overlay_offset_changed(self, *_):
        if not hasattr(self, "preview"):
            return
        self.overlay_dx = self.overlay_x_spin.value()
        self.overlay_dy = self.overlay_y_spin.value()
        self.preview.set_overlay_offset(self.overlay_dx, self.overlay_dy)
        save_config({"overlay_dx": self.overlay_dx, "overlay_dy": self.overlay_dy})
        self._set_status(f"Text-box alignment: X {self.overlay_dx}, Y {self.overlay_dy}")

    def _reset_overlay_offset(self):
        self.overlay_x_spin.setValue(0)
        self.overlay_y_spin.setValue(0)
        self._overlay_offset_changed()

    def _refresh_actions(self):
        has_data = bool(self.extracted)
        self.save_training_btn.setEnabled(has_data and bool(self.raw_text))  # Restored invoices have no text.
        self.run_checks_btn.setEnabled(has_data)
        self.generate_btn.setEnabled(has_data)
        self.save_ubl_btn.setEnabled(has_data)
        self._refresh_batch_actions()

    def _mark_dirty(self, *_):
        if self.extracted and not self._loading_form:
            self._set_hint("hint_training")
            # The XML no longer matches the fields; saving generates it again.
            self.ubl_xml = ""
            self.ubl_text.clear()
            if 0 <= self.current_batch_index < len(self.batch_items):
                self.batch_items[self.current_batch_index]["status"] = "Reviewed"
                self._refresh_batch_table(keep_selection=True)

    def _browse_file(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Select invoice(s)",
            "",
            "Invoices (*.pdf *.jpg *.jpeg *.png *.bmp *.tiff);;All files (*.*)",
        )
        if not paths:
            return
        self._add_batch_files(paths)

    def _add_batch_files(self, paths: list[str]):
        existing = {str(Path(item["path"]).resolve()).lower() for item in self.batch_items}
        first_new_index = -1
        for path in paths:
            resolved = str(Path(path).resolve()).lower()
            if resolved in existing:
                continue
            if first_new_index < 0:
                first_new_index = len(self.batch_items)
            self.batch_items.append(
                {
                    "path": path,
                    "status": "Queued",
                    "data": {},
                    "raw_text": "",
                    "ubl_xml": "",
                    "output_path": "",
                }
            )
            existing.add(resolved)
        self._refresh_batch_table()
        if first_new_index >= 0:
            self._open_batch_item(first_new_index)

    def _batch_index_for(self, path: str) -> int:
        return next((i for i, item in enumerate(self.batch_items) if item["path"] == path), -1)

    def _restore_batch_queue(self, open_current: bool):
        self.batch_items, index = load_batch_queue()
        self._refresh_batch_table()
        missing = queue_has_missing_files(self.batch_items)
        if missing:
            self._set_status(f"{len(missing)} invoice(s) in the batch can no longer be found.")
        if open_current and index >= 0 and self.batch_items[index]["path"] not in missing:
            self._open_batch_item(index)

    def _save_batch_queue(self):
        try:
            save_batch_queue(self.batch_items, self.current_batch_index)
        except OSError as exc:
            self._set_status(f"Could not save the batch queue: {exc}")

    def closeEvent(self, event):
        self._batch_save_timer.stop()
        self._store_current_batch_state()
        self._save_batch_queue()
        super().closeEvent(event)

    def _clear_invoice_state(self):
        self.extracted = {}
        self.raw_text = ""
        self.ubl_xml = ""
        if hasattr(self, "ubl_text"):
            self.ubl_text.clear()
        for widget in self.fields.values():
            if isinstance(widget, QComboBox):
                widget.setCurrentText("")
            elif isinstance(widget, QLineEdit):
                widget.clear()
        self.tax_rows = []
        self.item_rows = []
        if hasattr(self, "tax_table"):
            self._refresh_tax_table()
        if hasattr(self, "items_table"):
            self._refresh_items_table()
        if hasattr(self, "checks_table"):
            self.checks_table.setRowCount(0)
        self._refresh_actions()

    def _store_current_batch_state(self):
        if not (0 <= self.current_batch_index < len(self.batch_items)):
            return
        item = self.batch_items[self.current_batch_index]
        if self.extracted:
            item["data"] = self._collect_all()
            item["raw_text"] = self.raw_text
            item["ubl_xml"] = self.ubl_xml
            if item.get("status") in {"Queued", "Extracted"}:
                item["status"] = "Reviewed"

    def _open_batch_item(self, index: int):
        if not (0 <= index < len(self.batch_items)):
            return
        if index != self.current_batch_index:
            self._store_current_batch_state()
        self.current_batch_index = index
        item = self.batch_items[index]
        path = item["path"]
        self.invoice_path = path
        self.path_edit.setText(path)
        self._clear_invoice_state()
        data = dict(item.get("data") or {})
        if data:
            self.raw_text = item.get("raw_text", "")
            self.extracted = data
            self.ubl_xml = item.get("ubl_xml", "")
            self._populate_form()
            self.ubl_text.setPlainText(self.ubl_xml)
            self._refresh_actions()
        self._set_hint("hint_file")
        self._load_preview(path)
        self._refresh_batch_table(keep_selection=True)

    def _batch_selection_changed(self):
        if self._refreshing_batch_table:
            return
        row = self.batch_table.currentRow()
        if 0 <= row < len(self.batch_items) and row != self.current_batch_index:
            self._open_batch_item(row)

    def _refresh_batch_table(self, keep_selection: bool = False):
        if not hasattr(self, "batch_table"):
            return
        selected = self.current_batch_index if keep_selection else self.batch_table.currentRow()
        self._refreshing_batch_table = True
        self.batch_table.setRowCount(len(self.batch_items))
        for row, item in enumerate(self.batch_items):
            data = item.get("data") or {}
            output_name = build_output_filename(data, self.output_blocks, item.get("path", ""))
            values = [row + 1, Path(item.get("path", "")).name, item.get("status", "Queued"), output_name]
            for col, value in enumerate(values):
                self.batch_table.setItem(row, col, QTableWidgetItem(str(value)))
        if 0 <= selected < len(self.batch_items):
            self.batch_table.setCurrentCell(selected, 0)
        self._refreshing_batch_table = False
        self._refresh_batch_actions()
        self._batch_save_timer.start()

    def _refresh_batch_actions(self):
        count = len(self.batch_items)
        current = self.current_batch_index
        for name in ("batch_prev_btn", "batch_next_btn", "batch_save_next_btn"):
            if not hasattr(self, name):
                return
        self.batch_prev_btn.setEnabled(current > 0)
        self.batch_next_btn.setEnabled(0 <= current < count - 1)
        self.batch_save_next_btn.setEnabled(bool(self.extracted) and count > 0)

    def _previous_batch_item(self):
        if self.current_batch_index > 0:
            self._open_batch_item(self.current_batch_index - 1)

    def _next_batch_item(self):
        if 0 <= self.current_batch_index < len(self.batch_items) - 1:
            self._open_batch_item(self.current_batch_index + 1)

    def _remove_current_batch_item(self):
        row = self.batch_table.currentRow() if hasattr(self, "batch_table") else self.current_batch_index
        if not (0 <= row < len(self.batch_items)):
            return
        self.batch_items.pop(row)
        if not self.batch_items:
            self.current_batch_index = -1
            self.invoice_path = ""
            self.path_edit.clear()
            self._clear_invoice_state()
            self._refresh_batch_table()
            return
        self.current_batch_index = min(row, len(self.batch_items) - 1)
        self._open_batch_item(self.current_batch_index)

    def _output_blocks_changed(self, *_):
        if not hasattr(self, "output_block_checks"):
            return
        blocks = [key for key, _label in OUTPUT_NAME_BLOCKS if self.output_block_checks[key].isChecked()]
        self.output_blocks = blocks or list(DEFAULT_OUTPUT_BLOCKS)
        save_config({"output_blocks": self.output_blocks})
        self._refresh_batch_table(keep_selection=True)

    def _output_dir_changed(self):
        if not hasattr(self, "output_dir_edit"):
            return
        self.output_dir = self.output_dir_edit.text().strip()
        save_config({"output_dir": self.output_dir})

    def _choose_output_dir(self):
        folder = QFileDialog.getExistingDirectory(self, "Select output folder", self.output_dir or "")
        if not folder:
            return
        self.output_dir = folder
        self.output_dir_edit.setText(folder)
        save_config({"output_dir": folder})

    def _current_output_filename(self) -> str:
        data = self._collect_all() if self.extracted else {}
        return build_output_filename(data, self.output_blocks, self.invoice_path)

    def _save_current_ubl_to_output_dir(self, advance: bool = False):
        if not self.ubl_xml:
            self._generate_ubl()
            if not self.ubl_xml:
                return
        self._output_dir_changed()
        folder = self.output_dir
        if not folder:
            folder = str(Path(self.invoice_path).parent) if self.invoice_path else ""
        if not folder:
            self._choose_output_dir()
            folder = self.output_dir
        if not folder:
            return
        target = Path(folder) / self._current_output_filename()
        if target.exists():
            if QMessageBox.question(self, "Overwrite UBL", f"Overwrite existing file?\n\n{target}") != QMessageBox.Yes:
                return
        target.write_text(self.ubl_xml, encoding="utf-8")
        self._set_status(f"UBL saved to {target}")
        if 0 <= self.current_batch_index < len(self.batch_items):
            self.batch_items[self.current_batch_index]["status"] = "Saved"
            self.batch_items[self.current_batch_index]["output_path"] = str(target)
            self.batch_items[self.current_batch_index]["data"] = self._collect_all()
            self.batch_items[self.current_batch_index]["ubl_xml"] = self.ubl_xml
            self._refresh_batch_table(keep_selection=True)
        if advance and 0 <= self.current_batch_index < len(self.batch_items) - 1:
            self._open_batch_item(self.current_batch_index + 1)

    def _load_preview(self, path: str):
        try:
            suffix = Path(path).suffix.lower()
            self.page_images.clear()
            self.page_words.clear()
            self.page_sizes.clear()
            if suffix == ".pdf":
                import pdfplumber
                import pypdfium2 as pdfium

                doc = pdfium.PdfDocument(path)
                for page in doc:
                    pil = page.render(scale=PREVIEW_RENDER_SCALE).to_pil().convert("RGBA")
                    image = QImage(pil.tobytes(), pil.width, pil.height, pil.width * 4, QImage.Format_RGBA8888).copy()
                    self.page_images.append(QPixmap.fromImage(image))
                try:
                    with pdfplumber.open(path) as pdf:
                        self.page_words = [page.extract_words() or [] for page in pdf.pages]
                        self.page_sizes = [(float(page.width), float(page.height)) for page in pdf.pages]
                except Exception:
                    self.page_words = [None] * len(self.page_images)
                    self.page_sizes = [None] * len(self.page_images)
            else:
                from PIL import Image

                pil = Image.open(path).convert("RGBA")
                image = QImage(pil.tobytes(), pil.width, pil.height, pil.width * 4, QImage.Format_RGBA8888).copy()
                self.page_images.append(QPixmap.fromImage(image))
                self.page_words = [None]
                self.page_sizes = [None]
            self.current_page = 0
            self._render_current_page()
        except Exception:
            show_copyable_error(self, "Preview failed", traceback.format_exc())

    def _render_current_page(self):
        if not self.page_images:
            return
        pix = self.page_images[self.current_page]
        scaled = pix.scaled(
            int(pix.width() * self.zoom),
            int(pix.height() * self.zoom),
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation,
        )
        words = self.page_words[self.current_page] if self.current_page < len(self.page_words) else None
        page_size = self.page_sizes[self.current_page] if self.current_page < len(self.page_sizes) else None
        self.preview.setPixmap(scaled)
        display_size = scaled.size() / (scaled.devicePixelRatio() or 1.0)
        self.preview.set_word_boxes(words, page_size, display_size)
        self.preview.set_overlay_offset(self.overlay_dx, self.overlay_dy)
        self.preview.set_show_boxes(self.highlight_check.isChecked())
        self.preview.resize(display_size)
        self.page_label.setText(self.s("preview_page", self.current_page + 1, len(self.page_images)))
        self.prev_btn.setEnabled(self.current_page > 0)
        self.next_btn.setEnabled(self.current_page < len(self.page_images) - 1)

    def _set_zoom_from_combo(self):
        self.zoom = float(self.zoom_combo.currentData())
        self._render_current_page()

    def _prev_page(self):
        if self.current_page > 0:
            self.current_page -= 1
            self._render_current_page()

    def _next_page(self):
        if self.current_page < len(self.page_images) - 1:
            self.current_page += 1
            self._render_current_page()

    def _run_extraction(self):
        path = self.path_edit.text().strip()
        if not path:
            QMessageBox.warning(self, "", self.s("no_file"))
            return
        if not Path(path).exists():
            show_copyable_error(self, "File not found", self.s("not_found", path))
            return
        llm = dict(self.llm_config)
        if is_cloud_provider(llm["provider"]) and not llm["api_key"]:
            self._open_ai_settings()
            return
        if not self._confirm_cloud_use(llm):
            return
        if path != self.invoice_path:
            self._store_current_batch_state()
            self.current_batch_index = self._batch_index_for(path)
            self.invoice_path = path
            self._clear_invoice_state()
            self._load_preview(path)
        self.extract_btn.setEnabled(False)
        self.extract_btn.setText(self.s("extracting"))
        self._set_hint("hint_extracting")
        self._set_status("Starting extraction...")
        self.worker = ExtractWorker(path, llm)
        self.worker.status.connect(self._set_status)
        self.worker.done.connect(self._extraction_done)
        self.worker.failed.connect(self._extraction_failed)
        start_worker(self.worker)

    def _confirm_cloud_use(self, llm: dict) -> bool:
        """Ask once per provider address before invoice text leaves the network."""
        if not sends_data_off_network(llm):
            return True
        agreed = list(load_config().get("cloud_consent") or [])
        if llm["base_url"] in agreed:
            return True
        answer = QMessageBox.question(
            self, self.s("ai_consent_title"), self.s("ai_consent", llm["label"], llm["base_url"])
        )
        if answer != QMessageBox.Yes:
            return False
        save_config({"cloud_consent": agreed + [llm["base_url"]]})
        return True

    def _extraction_done(self, path: str, data: dict):
        raw_text = data.pop("_raw_text", "")
        self.extract_btn.setEnabled(True)
        self.extract_btn.setText(self.s("extract"))
        index = self._batch_index_for(path)
        if index >= 0:
            self.batch_items[index].update(status="Extracted", data=dict(data), raw_text=raw_text, ubl_xml="")
        if path != self.invoice_path:
            # The user opened another invoice meanwhile; leave that form alone.
            self._refresh_batch_table(keep_selection=True)
            self._set_status(self.s("status_done_other", Path(path).name))
            return
        self.raw_text = raw_text
        self.extracted = data
        self.ubl_xml = ""
        self.ubl_text.clear()
        self._populate_form()
        self._set_status(self.s("status_done"))
        self._set_hint("hint_details")
        self._refresh_actions()
        self._refresh_training_count()
        self._refresh_batch_table(keep_selection=True)

    def _extraction_failed(self, path: str, message: str):
        self.extract_btn.setEnabled(True)
        self.extract_btn.setText(self.s("extract"))
        self._set_status(self.s("status_error", message.splitlines()[0]))
        index = self._batch_index_for(path)
        if index >= 0:
            self.batch_items[index]["status"] = "Failed"
            self._refresh_batch_table(keep_selection=True)
        show_copyable_error(self, "Extraction failed", message)

    def _populate_form(self):
        self._loading_form = True
        try:
            self._fill_form()
        finally:
            self._loading_form = False

    def _fill_form(self):
        for _, fields in HEADER_SECTIONS_DEF:
            for key, san_fn, _ in fields:
                value = self.extracted.get(key) or ""
                if value in ("null", None):
                    value = ""
                if san_fn and value:
                    value = san_fn(str(value))
                widget = self.fields.get(key)
                if isinstance(widget, QComboBox):
                    widget.setCurrentText(str(value) if value else "")
                elif isinstance(widget, QLineEdit):
                    widget.setText(str(value) if value else "")

        self.tax_rows = [
            {
                "rate": sanitise_pct(row.get("rate", "")),
                "base": sanitise_amount(row.get("base", "")),
                "amount": sanitise_amount(row.get("amount", "")),
            }
            for row in (self.extracted.get("tax_lines") or [])
        ]
        self.item_rows = []
        for item in self.extracted.get("line_items") or []:
            row = {}
            for cid, _, _ in ITEM_COLS_DEF:
                if cid in ("unit_price", "net_amount"):
                    row[cid] = sanitise_amount(item.get(cid, ""))
                elif cid in ("discount_pct", "discount_unit", "vat_rate"):
                    row[cid] = sanitise_pct(item.get(cid, ""))
                elif cid == "net_incl_vat":
                    row[cid] = ""
                else:
                    row[cid] = str(item.get(cid, "") or "")
            extracted_net = row["net_amount"]
            row = self._recalc_item(row)
            # Keep the invoice's own amount, so the checks can flag a mismatch.
            if extracted_net and extracted_net != row["net_amount"]:
                row["net_amount"] = extracted_net
                row["net_incl_vat"] = f"{to_float(extracted_net) * (1 + to_float(row['vat_rate']) / 100):.2f}"
            self.item_rows.append(row)
        self._refresh_tax_table()
        self._refresh_items_table()
        self._run_checks(switch_tab=False)
        self.tabs.setCurrentIndex(0)

    def _refresh_tax_table(self):
        self.tax_table.blockSignals(True)
        self.tax_table.setRowCount(len(self.tax_rows))
        for row_idx, row in enumerate(self.tax_rows):
            for col_idx, (key, _, _) in enumerate(TAX_COLS_DEF):
                self.tax_table.setItem(row_idx, col_idx, QTableWidgetItem(str(row.get(key, ""))))
        self.tax_table.blockSignals(False)

    def _refresh_items_table(self):
        self.items_table.blockSignals(True)
        self.items_table.setRowCount(len(self.item_rows))
        for row_idx, row in enumerate(self.item_rows):
            for col_idx, (key, _, _) in enumerate(ITEM_COLS_DEF):
                item = QTableWidgetItem(str(row.get(key, "")))
                if key == "net_incl_vat":
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                    item.setForeground(QBrush(QColor("#cbd5e1")))
                self.items_table.setItem(row_idx, col_idx, item)
        self.items_table.blockSignals(False)

    def _tax_item_changed(self, item: QTableWidgetItem):
        row = item.row()
        col = item.column()
        if row >= len(self.tax_rows):
            return
        key = TAX_COLS_DEF[col][0]
        value = sanitise_pct(item.text()) if key == "rate" else sanitise_amount(item.text())
        self.tax_rows[row][key] = value
        self._mark_dirty()

    def _item_changed(self, item: QTableWidgetItem):
        row = item.row()
        col = item.column()
        if row >= len(self.item_rows):
            return
        key = ITEM_COLS_DEF[col][0]
        if key == "net_incl_vat":
            return
        value = item.text()
        if key in ("unit_price", "net_amount"):
            value = sanitise_amount(value)
        elif key in ("discount_pct", "discount_unit", "vat_rate"):
            value = sanitise_pct(value)
        self.item_rows[row][key] = value
        self.item_rows[row] = self._recalc_item(self.item_rows[row])
        self._refresh_items_table()
        self._mark_dirty()

    def _add_tax_row(self):
        self.tax_rows.append({"rate": "", "base": "", "amount": ""})
        self._refresh_tax_table()
        self._mark_dirty()

    def _delete_tax_row(self):
        row = self.tax_table.currentRow()
        if 0 <= row < len(self.tax_rows):
            self.tax_rows.pop(row)
            self._refresh_tax_table()
            self._mark_dirty()

    def _add_item_row(self):
        self.item_rows.append({key: "" for key, _, _ in ITEM_COLS_DEF})
        self._refresh_items_table()
        self._mark_dirty()

    def _delete_item_row(self):
        row = self.items_table.currentRow()
        if 0 <= row < len(self.item_rows):
            self.item_rows.pop(row)
            self._refresh_items_table()
            self._mark_dirty()

    def _recalc_item(self, row: dict) -> dict:
        try:
            price = to_float(row.get("unit_price", ""))
            qty = to_float(row.get("quantity", ""))
            pct = to_float(row.get("discount_pct", ""))
            dpu = to_float(row.get("discount_unit", ""))
            if price and qty:
                if pct and not dpu:
                    row["discount_unit"] = f"{price * pct / 100:.6f}".rstrip("0").rstrip(".")
                elif dpu and not pct:
                    row["discount_pct"] = f"{dpu / price * 100:.4f}".rstrip("0").rstrip(".")
                net = (price - to_float(row.get("discount_unit", ""))) * qty
                row["net_amount"] = f"{net:.2f}"
                row["net_incl_vat"] = f"{net * (1 + to_float(row.get('vat_rate', '')) / 100):.2f}"
        except Exception:
            pass
        return row

    def _collect_all(self) -> dict:
        data = {}
        for _, fields in HEADER_SECTIONS_DEF:
            for key, san_fn, _ in fields:
                widget = self.fields.get(key)
                value = widget.currentText().strip() if isinstance(widget, QComboBox) else widget.text().strip()
                if key in ENUM_FIELDS_DATA:
                    value = enum_display_to_code(value)
                elif san_fn and value:
                    value = san_fn(value)
                data[key] = value or None
        data["tax_lines"] = [
            {
                "rate": sanitise_pct(row.get("rate")),
                "base": sanitise_amount(row.get("base")),
                "amount": sanitise_amount(row.get("amount")),
            }
            for row in self.tax_rows
        ]
        computed = {"net_incl_vat", "discount_unit"}
        data["line_items"] = [{k: v for k, v in row.items() if k not in computed} for row in self.item_rows]
        return data

    def _run_checks(self, switch_tab: bool = True):
        if not self.extracted:
            return
        from peppol_checks import validate_for_export

        from evidence import check_against_text

        data = self._collect_all()
        issues = validate_for_export(data) + check_against_text(data, self.raw_text, load_my_company())
        self.checks_table.setRowCount(len(issues))
        colors = {"error": "#fb7185", "warn": "#facc15", "ok": "#34d399"}
        for row, issue in enumerate(issues):
            values = [issue["code"], issue["severity"], issue["message"]]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setForeground(QBrush(QColor(colors.get(issue["severity"], "#f5f7fa"))))
                self.checks_table.setItem(row, col, item)
        if not issues:
            self.checks_table.setRowCount(1)
            self.checks_table.setItem(0, 0, QTableWidgetItem("OK"))
            self.checks_table.setItem(0, 1, QTableWidgetItem("ok"))
            self.checks_table.setItem(0, 2, QTableWidgetItem("No internal invoice-data issues found."))
        if switch_tab:
            self.tabs.setCurrentIndex(3)
            self._set_hint("hint_checks")

    def _generate_ubl(self):
        if not self.extracted:
            return
        data = self._collect_all()
        from peppol_checks import validate_for_export

        errors = [issue for issue in validate_for_export(data) if issue["severity"] == "error"]
        if errors:
            preview = "\n".join(f"- {issue['message']}" for issue in errors[:8])
            if len(errors) > 8:
                preview += f"\n- ... and {len(errors) - 8} more"
            if QMessageBox.question(
                self,
                "Invoice checks",
                f"Invoice data has errors and may not produce valid UBL.\n\n{preview}\n\nGenerate anyway?",
            ) != QMessageBox.Yes:
                return
        from ubl_builder import build_ubl, ubl_to_string

        self.ubl_xml = ubl_to_string(build_ubl(data))
        self.ubl_text.setPlainText(self.ubl_xml)
        self.tabs.setCurrentIndex(4)
        self._set_status(self.s("ubl_gen_ok"))
        self._set_hint("hint_done")
        if 0 <= self.current_batch_index < len(self.batch_items):
            self.batch_items[self.current_batch_index]["status"] = "Generated"
            self.batch_items[self.current_batch_index]["data"] = data
            self.batch_items[self.current_batch_index]["ubl_xml"] = self.ubl_xml
            self._refresh_batch_table(keep_selection=True)

    def _save_ubl_as(self):
        if not self.ubl_xml:
            self._generate_ubl()
            if not self.ubl_xml:
                return
        default_name = self._current_output_filename()
        default_path = str(Path(self.output_dir) / default_name) if self.output_dir else default_name
        path, _ = QFileDialog.getSaveFileName(self, "Save UBL XML", default_path, "XML files (*.xml)")
        if path:
            Path(path).write_text(self.ubl_xml, encoding="utf-8")
            self._set_status(f"UBL saved to {path}")
            if 0 <= self.current_batch_index < len(self.batch_items):
                self.batch_items[self.current_batch_index]["status"] = "Saved"
                self.batch_items[self.current_batch_index]["output_path"] = path
                self.batch_items[self.current_batch_index]["data"] = self._collect_all()
                self.batch_items[self.current_batch_index]["ubl_xml"] = self.ubl_xml
                self._refresh_batch_table(keep_selection=True)

    def _save_training(self):
        if not self.extracted:
            QMessageBox.information(self, "", self.s("nothing_to_save"))
            return
        if QMessageBox.question(self, self.s("save_reviewed_title"), self.s("save_reviewed_confirm")) != QMessageBox.Yes:
            return
        from extractor import load_corrections, save_correction

        save_correction(self.raw_text, self.extracted, self._collect_all())
        self._refresh_training_count()
        self._refresh_training_list()
        QMessageBox.information(self, self.s("save_ok"), self.s("save_reviewed_done", len(load_corrections())))

    def _refresh_training_count(self):
        try:
            from extractor import load_corrections

            n = len(load_corrections())
            suffix = "s" if n != 1 and self.lang == "en" else ""
            self.training_label.setText(self.s("training_lbl", n, suffix))
        except Exception:
            self.training_label.setText("")

    def _refresh_training_list(self):
        if not hasattr(self, "training_table"):
            return
        try:
            from extractor import load_corrections

            examples = load_corrections()
        except Exception:
            examples = []
        self.training_examples = examples
        self.training_table.setRowCount(len(examples))
        for row, example in enumerate(examples):
            corr = example.get("correct_output") or example.get("corrected") or example.get("extracted") or {}
            values = [
                row + 1,
                corr.get("supplier_name") or "?",
                corr.get("invoice_id") or "?",
                corr.get("issue_date") or "?",
                corr.get("total_incl_vat") or "?",
                len(corr.get("line_items") or []),
            ]
            for col, value in enumerate(values):
                self.training_table.setItem(row, col, QTableWidgetItem(str(value)))

    def _delete_training_entry(self):
        row = self.training_table.currentRow()
        if row < 0 or row >= len(getattr(self, "training_examples", [])):
            return
        if QMessageBox.question(self, "Delete training example", "Delete selected reviewed example?") != QMessageBox.Yes:
            return
        from extractor import load_corrections, save_corrections

        selected = self.training_examples[row]
        examples = [entry for entry in load_corrections() if entry != selected]
        save_corrections(examples)
        self._refresh_training_count()
        self._refresh_training_list()

    def _clean_training_entries(self):
        from audit_training import _clean_entries, _write_cleaned
        from extractor import load_corrections

        examples = load_corrections()
        cleaned, stats = _clean_entries(examples)
        remove_count = len(examples) - len(cleaned)
        if remove_count <= 0:
            QMessageBox.information(self, self.s("training_cleanup"), self.s("training_none_bad"))
            return
        if QMessageBox.question(self, self.s("training_cleanup"), self.s("training_confirm", remove_count)) != QMessageBox.Yes:
            return
        _write_cleaned(cleaned, stats)
        self._refresh_training_count()
        self._refresh_training_list()

    def _refresh_models(self):
        """Load the model list in the background; a slow server must not freeze the window."""
        self._set_status(self.s("ai_loading", self.llm_config["label"]))
        worker = ModelListWorker(dict(self.llm_config), (self.gpu_info or {}).get("vram_mb"))
        worker.done.connect(self._models_loaded)
        start_worker(worker)

    def _models_loaded(self, llm: dict, choices):
        current = self.llm_config
        if any(llm[key] != current[key] for key in ("provider", "base_url", "api_key")):
            return  # Settings changed while this list was loading.
        self.model_combo.blockSignals(True)
        selected = fill_model_combo(self.model_combo, self.s, llm["provider"], choices, current["model"])
        self.model_combo.blockSignals(False)
        if selected and selected != current["model"]:
            current["model"] = selected
            save_llm_settings(current)
        if choices.error:
            self._set_status(self.s("ai_failed", choices.error.splitlines()[0]))
        elif not choices.models:
            self._set_status(self.s("ai_no_models"))
        else:
            self._set_status(self.s("ai_connected", len(choices.models)))

    def _gpu_detected(self, info: dict):
        self.gpu_info = info
        if info.get("has_gpu"):
            self.gpu_label.setText(f"{info.get('gpu_name')} ({info.get('vram')})")
        else:
            self.gpu_label.setText(self.s("cpu_only"))
        if not is_cloud_provider(self.llm_config["provider"]):
            self._refresh_models()  # The suggestion depends on video memory.

    def _switch_lang(self, lang: str):
        save_config({"lang": lang})
        QMessageBox.information(self, "Language", "Restart the Qt app to apply language changes cleanly.")

    def _on_tab_changed(self, index: int):
        if not self.extracted:
            self._set_hint("hint_file" if self.invoice_path else "hint_start")
            return
        hints = {
            0: "hint_details",
            1: "hint_tax",
            2: "hint_items",
            3: "hint_checks",
            4: "hint_ubl",
            5: "hint_batch",
            6: "hint_training",
        }
        self._set_hint(hints.get(index, "hint_details"))


def main(argv: list[str] | None = None) -> int:
    app = QApplication(argv or sys.argv)
    app.setStyleSheet(STYLE)
    preload = sys.argv[1] if len(sys.argv) > 1 else None
    window = InvoiceQtApp(preload)
    window.setAttribute(Qt.WA_DeleteOnClose, False)
    app._invoice_window = window
    window.show()
    print("Invoice AI Qt started. Close the window to return to PowerShell.")
    code = app.exec()
    if not wait_for_workers(1500):
        # A request can take minutes. Everything is saved, so do not wait for it.
        os._exit(code)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
