"""Custom PySide6 widgets: checkerboard transparency viewer, path/CDN rows, badge pills."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from quria.gui.theme import COLOR_AMBER, COLOR_GREEN, COLOR_MUTED, COLOR_PINK, COLOR_RED


class CheckerboardImageWidget(QWidget):
    """High-DPI transparent PNG preview widget rendered over an alpha checkerboard."""

    def __init__(self, placeholder: str = "No image", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._pixmap: Optional[QPixmap] = None
        self._placeholder = placeholder
        self._zoom_mode = "fit"  # "fit", "1x", "2x"
        self.setMinimumSize(220, 128)

    def set_image_path(self, path: Optional[Path]) -> bool:
        # Read replacements afresh instead of reusing Qt's file-backed pixmap cache.
        image = QImage(str(path)) if path is not None else QImage()
        self._pixmap = None if image.isNull() else QPixmap.fromImage(image)
        self.update()
        return self._pixmap is not None

    def set_zoom_mode(self, mode: str) -> None:
        self._zoom_mode = mode
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        rect = self.rect()
        tile = 10
        c1 = QColor("#1E2431")
        c2 = QColor("#293244")
        for y in range(0, rect.height(), tile):
            for x in range(0, rect.width(), tile):
                color = c1 if ((x // tile) + (y // tile)) % 2 == 0 else c2
                painter.fillRect(x, y, tile, tile, color)

        painter.setPen(QColor("#34415A"))
        painter.drawRect(rect.adjusted(0, 0, -1, -1))

        if self._pixmap is None or self._pixmap.isNull():
            painter.setPen(QColor(COLOR_MUTED))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._placeholder)
            return

        if self._zoom_mode == "1x":
            target = self._pixmap
        elif self._zoom_mode == "2x":
            target = self._pixmap.scaled(
                self._pixmap.width() * 2,
                self._pixmap.height() * 2,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        else:
            pad = 10
            avail_w = max(16, rect.width() - pad * 2)
            avail_h = max(16, rect.height() - pad * 2)
            target = self._pixmap.scaled(
                avail_w,
                avail_h,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )

        x = (rect.width() - target.width()) // 2
        y = (rect.height() - target.height()) // 2
        painter.drawPixmap(x, y, target)


class SourcePickerRow(QWidget):
    """Editable local path + optional CDN URL input with Browse button and status dot."""

    changed = Signal()

    def __init__(
        self,
        label: str,
        *,
        is_dir: bool = False,
        file_filter: str = "All Files (*.*)",
        show_cdn: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._is_dir = is_dir
        self._file_filter = file_filter

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 2, 0, 4)
        root.setSpacing(3)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        self.dot = QLabel("●")
        self.dot.setFixedWidth(14)
        self.title = QLabel(label)
        self.title.setStyleSheet("font-weight: 600; font-size: 11px;")
        self.status_hint = QLabel("")
        self.status_hint.setStyleSheet(f"color: {COLOR_MUTED}; font-size: 10px;")
        header.addWidget(self.dot)
        header.addWidget(self.title)
        header.addStretch(1)
        header.addWidget(self.status_hint)
        root.addLayout(header)

        local_row = QHBoxLayout()
        local_row.setContentsMargins(0, 0, 0, 0)
        local_row.setSpacing(4)
        self.local_edit = QLineEdit()
        self.local_edit.setPlaceholderText("Local folder..." if is_dir else "Local file...")
        self.local_edit.textChanged.connect(self._on_text_changed)
        browse_btn = QPushButton("Browse")
        browse_btn.setFixedWidth(64)
        browse_btn.clicked.connect(self._browse)
        local_row.addWidget(self.local_edit, 1)
        local_row.addWidget(browse_btn)
        root.addLayout(local_row)

        self.cdn_edit: Optional[QLineEdit] = None
        if show_cdn:
            self.cdn_edit = QLineEdit()
            self.cdn_edit.setPlaceholderText("Optional CDN / GitHub raw URL (https://...)")
            self.cdn_edit.textChanged.connect(self._on_text_changed)
            root.addWidget(self.cdn_edit)

        self.set_status("WARNING", "")

    @Slot(str)
    def _on_text_changed(self, _text: str) -> None:
        self.changed.emit()

    def _browse(self) -> None:
        start = self.local_edit.text().strip() or str(Path.cwd())
        if self._is_dir:
            chosen = QFileDialog.getExistingDirectory(self, f"Select {self.title.text()}", start)
        else:
            chosen, _ = QFileDialog.getOpenFileName(
                self, f"Select {self.title.text()}", start, self._file_filter
            )
        if chosen:
            self.local_edit.setText(chosen)

    def set_values(self, local_path: str, cdn_url: str = "") -> None:
        self.local_edit.blockSignals(True)
        self.local_edit.setText(local_path or "")
        self.local_edit.blockSignals(False)
        if self.cdn_edit is not None:
            self.cdn_edit.blockSignals(True)
            self.cdn_edit.setText(cdn_url or "")
            self.cdn_edit.blockSignals(False)

    def local_value(self) -> str:
        return self.local_edit.text().strip()

    def cdn_value(self) -> str:
        return self.cdn_edit.text().strip() if self.cdn_edit is not None else ""

    def set_status(self, status: str, detail: str = "") -> None:
        colors = {
            "OK": COLOR_GREEN,
            "CDN_READY": COLOR_PINK,
            "PROTECTED": COLOR_GREEN,
            "WARNING": COLOR_AMBER,
            "MISSING": COLOR_RED,
        }
        col = colors.get(status, COLOR_MUTED)
        self.dot.setStyleSheet(f"color: {col}; font-size: 12px;")
        self.status_hint.setText(status)
        self.setToolTip(detail)


class SummaryBadgeButton(QPushButton):
    """Clickable triage bucket filter chip."""

    def __init__(self, key: str, label: str, on_click: Callable[[str], None], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.key = key
        self._label = label
        self.setObjectName("BadgeBtn")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_count(0)
        self.set_active(False)
        self.clicked.connect(lambda: on_click(self.key))

    def set_count(self, count: int) -> None:
        self.setText(f"{self._label} ({count})")

    def set_active(self, active: bool) -> None:
        self.setProperty("active", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)
