"""Kyouka launcher settings and the shared Name / Serif source status."""

from __future__ import annotations

from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from quria.core.config import KyoukaSyncConfig, QuriaConfig
from quria.core.jp_check import JPCheck
from quria.core.jp_sync import JPSync, valid_png
from quria.core.name_paths import NAME_RE, SERIF_RE
from quria.gui.widgets import SourcePickerRow


class KyoukaSettings(QGroupBox):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__("Kyouka • JP sources")
        layout = QVBoxLayout(self)
        self.root = SourcePickerRow("Installation folder", is_dir=True, show_cdn=False)
        self.python = SourcePickerRow("Python launcher", show_cdn=False)
        self.python.local_edit.setPlaceholderText("py")
        self.args = QPlainTextEdit()
        self.args.setAcceptDrops(False)
        self.args.setMaximumHeight(56)
        self.args.setTabChangesFocus(True)
        self.args.setPlaceholderText("Leave blank for a direct Python executable")
        for row in (self.root, self.python):
            # Launcher diagnostics come from Check JP sources, outside local preflight.
            row.dot.hide()
            row.status_hint.hide()
            layout.addWidget(row)
            row.changed.connect(self.changed.emit)
        layout.addWidget(QLabel("Launcher arguments (one per line)"))
        layout.addWidget(self.args)
        self.args.textChanged.connect(self.changed.emit)

    def populate(self, settings: KyoukaSyncConfig) -> None:
        self.root.set_values(settings.root)
        self.python.set_values(settings.python)
        self.args.setPlainText("\n".join(settings.python_args))

    def apply(self, settings: KyoukaSyncConfig) -> None:
        settings.root = self.root.local_value()
        settings.python = self.python.local_value() or "py"
        args = self.args.toPlainText()
        if args != "\n".join(settings.python_args):
            settings.python_args = args.splitlines()


def sync_summary(result: JPSync) -> str:
    names = sum(bundle.startswith("unit_chara_name_") for bundle in result.added)
    serifs = len(result.added) - names
    return (f"JP sync {result.status} • Added {names} Name, {serifs} Serif • "
            f"Repaired {len(result.repaired)} • Failed {len(result.failed)}")


class JPSourceBar(QWidget):
    """Keep a failed preview actionable even if a presence check finishes later."""

    def __init__(self) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 4, 16, 4)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.switch_db = QPushButton("Switch to Kyouka DB")
        self.switch_db.setObjectName("PrimaryBtn")
        self.use_detected = QPushButton("Use detected Kyouka folder")
        self.use_detected.hide()
        self.check = QPushButton("Check JP sources")
        self.update_sources = QPushButton("Update JP sources")
        self.update_sources.setObjectName("PrimaryBtn")
        layout.addWidget(self.status, 1)
        layout.addWidget(self.switch_db)
        layout.addWidget(self.use_detected)
        layout.addWidget(self.check)
        layout.addWidget(self.update_sources)
        self.report: JPCheck | None = None
        self.repair: Path | None = None
        self.issue = ""
        self.reset("JP sources unchecked")

    @property
    def actionable(self) -> bool:
        if self.report and self.report.kyouka_db_path:
            return False
        if self.repair:
            return True
        return self.report is not None and (
            self.report.db_status == "update_available" or any(self.report.missing.values())
        )

    @staticmethod
    def detected_root(config: QuriaConfig) -> Path | None:
        if config.kyouka_sync.root:
            return None
        try:
            db = config.sources.master_db.resolved_local_path(config.base_dir)
            if db and (db.parent / "kyouka_asset_explorer.py").is_file():
                return db.parent
        except (OSError, RuntimeError, ValueError):
            # A partially typed path need not resolve.
            pass
        return None

    def refresh_discovery(self, config: QuriaConfig) -> None:
        root = self.detected_root(config)
        self.use_detected.setVisible(root is not None)
        self.use_detected.setToolTip(str(root) if root else "")

    def reset(self, message: str, *, keep_issue: bool = False) -> None:
        self.report = None
        if not keep_issue:
            self.repair = None
            self.issue = ""
        self.show_message(message)

    def show_message(self, message: str, details: str = "") -> None:
        self.status.setText("\n".join(filter(None, (message, self.issue))))
        self.status.setToolTip(details)
        target = self.report.kyouka_db_path if self.report else None
        self.switch_db.setVisible(bool(target))
        self.switch_db.setToolTip(
            f"Use {target}\nSaves current settings if a config file is loaded, then checks JP sources."
            if target else ""
        )
        self.update_sources.setVisible(self.actionable)
        scope = "Update the Master DB if needed and fetch missing Name and Serif PNGs."
        if self.repair:
            scope += f"\nAlso verify and repair only this existing file if damaged:\n{self.repair}"
        self.update_sources.setToolTip(scope + "\nClose other Kyouka writers first.")

    def present(self, report: JPCheck) -> None:
        self.report = report
        counts = "Coverage unknown"
        if report.missing:
            counts = (f"Missing {len(report.missing.get('name', []))} Name, "
                      f"{len(report.missing.get('serif', []))} Serif")
        db = report.db_status.replace("_", " ")
        if not report.remote_version and db == "update available":
            db = "update unconfirmed"
        summary = (f"JP DB {report.active_version or '?'} • Remote {report.remote_version or '?'} "
                   f"({db}) • {counts}")
        if report.coverage == "unverified":
            summary += f" • Unverified ({len(report.unresolved)} unresolved)"
        details = list(report.warnings)
        if isinstance(report, JPSync):
            details.extend(f"{key}: {value}" for key, value in report.failed.items())
        if report.kyouka_db_path:
            summary = "Master DB paths differ. Hover for both paths."
        elif isinstance(report, JPSync) and report.status == "cancelled":
            summary += "\nSync cancelled. Check JP sources again to resume."
        elif details:
            summary += "\n" + details[0][:140]
        if report.kyouka_version:
            details.append(f"Kyouka {report.kyouka_version}")
        details.extend(report.unresolved)
        self.show_message(summary, "\n".join(details))

    def inspect_failure(self, config: QuriaConfig, path: Path) -> None:
        """Only diagnose the implicated source, never a snapshot, EN file or entire folder."""
        repair = None
        try:
            root = config.sources.jp_textures.resolved_local_path(config.base_dir)
            if not root:
                return
            path = path.absolute()
            family = path.parent.name.lower()
            pattern = {"name": NAME_RE, "serif": SERIF_RE}.get(family)
            if not pattern or not pattern.fullmatch(path.name) or path.parent != root / "a" / "unit" / family:
                return
            if path.resolve() != path:
                self.issue = f"Redirected JP source • Check {path.name} manually."
            elif valid_png(path):
                self.issue = f"{path.name} passed PNG validation. Check preview access."
            else:
                repair = path
                self.issue = f"Damaged {path.name} • Update JP sources will also repair this file."
        except FileNotFoundError:
            self.issue = f"{path.name} is missing. Check JP sources again."
        except (OSError, ValueError, RuntimeError, Image.DecompressionBombError) as exc:
            self.issue = f"Cannot read {path.name} • Check file access. {str(exc)[:100]}"
        self.repair = repair
        if self.report:
            self.present(self.report)
        else:
            self.show_message("JP sources")
