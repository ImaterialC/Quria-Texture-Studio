"""Serif GitHub settings and translation request presentation."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from quria.core.config import GitHubTLConfig
from quria.modules.serif.tl_sync import TranslationRequest


class TranslationSettings(QGroupBox):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__("GitHub • Serif Translation")
        layout = QFormLayout(self)
        layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.enabled_check = QCheckBox("Check on startup")
        self.enabled_check.toggled.connect(lambda: self.changed.emit())
        layout.addRow(self.enabled_check)
        self.fields = {}
        for name, label in (("repo", "Repository"), ("branch", "Branch"), ("path_prefix", "Folder")):
            edit = QLineEdit()
            edit.textChanged.connect(lambda: self.changed.emit())
            self.fields[name] = edit
            layout.addRow(label, edit)

    def populate(self, cfg: GitHubTLConfig) -> None:
        self.enabled_check.setChecked(cfg.enabled)
        for name, edit in self.fields.items():
            edit.setText(getattr(cfg, name))

    def apply(self, cfg: GitHubTLConfig) -> None:
        cfg.enabled = self.enabled_check.isChecked()
        for name, edit in self.fields.items():
            setattr(cfg, name, edit.text().strip())


def show_request(parent: QWidget, result: TranslationRequest) -> None:
    dialog = QDialog(parent)
    dialog.setWindowTitle("GitHub MCP • Translation request")
    dialog.resize(740, 480)
    layout = QVBoxLayout(dialog)
    status = QLabel(result.summary() + "\nPrompt copied to clipboard.")
    status.setWordWrap(True)
    layout.addWidget(status)
    text = QPlainTextEdit()
    text.setPlainText(result.prompt)
    text.setReadOnly(True)
    layout.addWidget(text)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dialog.reject)
    copy = buttons.addButton("Copy Prompt", QDialogButtonBox.ButtonRole.ActionRole)
    copy.clicked.connect(lambda: QApplication.clipboard().setText(result.prompt))
    folder = buttons.addButton("Show Local Batch Location", QDialogButtonBox.ButtonRole.ActionRole)
    folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(result.local_path).parent))))
    layout.addWidget(buttons)
    QApplication.clipboard().setText(result.prompt)
    dialog.exec()
    dialog.deleteLater()
