"""Dialog for the user's own company details."""

from __future__ import annotations

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QMessageBox, QVBoxLayout, QWidget

from my_company import FIELDS, company_problems, save_my_company


class MyCompanyDialog(QDialog):
    def __init__(self, parent: QWidget, strings, company: dict):
        super().__init__(parent)
        self.s = strings
        self.setWindowTitle(self.s("company_title"))
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        info = QLabel(self.s("company_info"))
        info.setWordWrap(True)
        layout.addWidget(info)

        form = QFormLayout()
        layout.addLayout(form)
        self.edits: dict[str, QLineEdit] = {}
        for key in FIELDS:
            edit = QLineEdit(str(company.get(key) or ""))
            self.edits[key] = edit
            form.addRow(self.s("company_fields")[key], edit)
        self.edits["endpoint"].setPlaceholderText(self.s("company_endpoint_hint"))

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText(self.s("ai_save"))
        buttons.button(QDialogButtonBox.Cancel).setText(self.s("ai_cancel"))
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self) -> dict:
        return {key: edit.text().strip() for key, edit in self.edits.items()}

    def _save(self):
        company = self.values()
        # Emptying every field switches the setting off.
        problems = company_problems(company) if any(company.values()) else []
        if problems:
            message = self.s("company_problems", "\n".join(f"- {problem}" for problem in problems))
            if not company["name"]:
                QMessageBox.warning(self, self.s("company_title"), problems[0])
                return
            if QMessageBox.question(self, self.s("company_title"), message) != QMessageBox.Yes:
                return
        save_my_company(company)
        self.accept()
