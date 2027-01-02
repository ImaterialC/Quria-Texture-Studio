"""Quria: PriconneRe:TL Texture Studio — Main PySide6 Desktop Window (by Cornelia)."""

from __future__ import annotations

import sys
from collections import Counter
from copy import deepcopy
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QPoint, QSignalBlocker, Qt, QThread, QTimer, QUrl, Slot
from PySide6.QtGui import QCloseEvent, QColor, QDesktopServices, QDropEvent, QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from quria import APP_AUTHOR, APP_BRANDING, APP_TITLE, __version__
from quria.cli.main import build_cli_command
from quria.core.config import QuriaConfig, init_default_config, load_config, save_config
from quria.core.jp_check import JPCheck, JPChecker
from quria.core.jp_sync import JPSync, sync_jp
from quria.core.name_resolver import add_jp_override
from quria.core.plugin import (
    BUCKET_EXACT_MATCH,
    BUCKET_EXISTING,
    BUCKET_MISSING_MASTER,
    BUCKET_NEEDS_RECOLOR,
    BUCKET_SPECIAL_STYLE,
    BUCKET_UNMAPPED_TEXT,
    PromoteResult,
    RunResult,
    TriageDecision,
)
from quria.core.recolor import InvalidPNGHeader
from quria.core.validator import ValidationSummary
from quria.gui.jp_sources import JPSourceBar, KyoukaSettings, sync_summary
from quria.gui.serif_tl import TranslationSettings, show_request
from quria.gui.theme import (
    COLOR_GOLD,
    COLOR_GREEN,
    COLOR_MUTED,
    COLOR_PINK,
    COLOR_RED,
    QURIA_STYLESHEET,
)
from quria.gui.widgets import (
    CheckerboardImageWidget,
    SourcePickerRow,
    SummaryBadgeButton,
    accept_path_drop,
    file_menu,
    local_drop_path,
    show_file_menu,
)
from quria.gui.workers import TaskWorker
from quria.modules import CaravanTextureModule, NameTextureModule, SerifTextureModule, create_default_registry
from quria.modules.name.qc import build_name_qc, set_qc_selection
from quria.modules.serif.ocr import (
    OcrResult,
    ocr_single_serif_image,
    run_serif_ocr,
    suspect_reason,
)
from quria.modules.serif.qc import (
    build_serif_qc,
    parse_serif_qc_filters,
    set_serif_qc_selection,
)
from quria.modules.serif.text_resolver import add_serif_override
from quria.modules.serif.tl_sync import (
    ImportResult,
    TranslationCheck,
    TranslationRequest,
    check_github_serif_tl,
    export_serif_tl_batch,
    import_local_serif_csv,
    sync_github_serif_tl,
)


class SerifOverrideDialog(QDialog):
    """Quick modal to enter EN serif text (and optional JP transcription) for a selected Serif banner."""

    def __init__(self, decision: TriageDecision, parent: QWidget | None = None, *,
                 config: QuriaConfig | None = None) -> None:
        super().__init__(parent)
        self._ocr_config = deepcopy(config) if config else QuriaConfig()
        self._jp_path = decision.jp_path
        self._ocr_worker: TaskWorker | None = None
        uid = decision.unit_id if decision.unit_id is not None else decision.texture_id
        var_tag = f"_{decision.variant}" if decision.variant and decision.variant != "base" else "base"
        self.setWindowTitle(f"Add / Edit EN Serif Text — {decision.filename}")
        self.resize(520, 260)

        layout = QVBoxLayout(self)
        header = QLabel(
            f"<b>{decision.filename}</b>  •  Unit <code>{uid}</code> ({var_tag} — {decision.variant_label or 'Serif'})"
            f"  •  {decision.unit_name or decision.unit_name_jp or 'Unknown'}  •  {decision.jp_dimensions}"
        )
        header.setWordWrap(True)
        layout.addWidget(header)

        jp_lbl = QLabel("Optional JP Source Transcription (for audit / Text/Character/*.txt matching):")
        self.jp_edit = QLineEdit(decision.source_text_jp or "")
        self.jp_edit.setPlaceholderText("e.g. よぉーっし！ あたしの、出番だー！")
        layout.addWidget(jp_lbl)
        jp_row = QHBoxLayout()
        jp_row.addWidget(self.jp_edit, 1)
        self.btn_ocr = QPushButton("OCR This Image")
        self.btn_ocr.setToolTip("Replace the JP field only. Saving English creates a manual override.")
        self.btn_ocr.clicked.connect(self._ocr_image)
        jp_row.addWidget(self.btn_ocr)
        layout.addLayout(jp_row)

        en_lbl = QLabel("English Serif text (one line, line breaks become spaces)")
        self.en_edit = QPlainTextEdit(decision.target_text_en or "")
        self.en_edit.setPlaceholderText("e.g. All right! Now it's Hiyori time!")
        self.en_edit.setMaximumHeight(96)
        layout.addWidget(en_lbl)
        layout.addWidget(self.en_edit)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _ocr_image(self) -> None:
        if self._ocr_worker:
            return
        worker = TaskWorker("ocr_image", lambda: ocr_single_serif_image(self._jp_path, self._ocr_config), self)
        self._ocr_worker = worker
        worker.finished.connect(self._image_finished)
        self.btn_ocr.setText("Reading…")
        self.setEnabled(False)
        worker.start()

    def reject(self) -> None:
        if not self._ocr_worker:
            super().reject()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._ocr_worker:
            event.ignore()
        else:
            super().closeEvent(event)

    @Slot()
    def _image_finished(self) -> None:
        worker = self._ocr_worker
        assert worker is not None
        self._ocr_worker = None
        worker.deleteLater()
        self.setEnabled(True)
        self.btn_ocr.setText("OCR This Image")
        if worker.error:
            QMessageBox.warning(self, "Local OCR failed", str(worker.error))
            return
        self.jp_edit.setText(worker.result)
        if reason := suspect_reason(worker.result):
            QMessageBox.information(self, "Check JP transcription", reason)

    def values(self) -> tuple[str, str]:
        return self.en_edit.toPlainText().strip(), self.jp_edit.text().strip()


class QuriaMainWindow(QMainWindow):
    """Main desktop studio window for Quria: PriconneRe:TL Texture Studio."""

    def __init__(self, config_path: Optional[Path] = None) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_BRANDING} (v{__version__})")
        self.resize(1380, 860)
        self.setAcceptDrops(True)

        self.registry = create_default_registry()
        self.config: QuriaConfig = QuriaConfig()
        self._saved_config = deepcopy(self.config)
        self.decisions: list[TriageDecision] = []
        self._filtered_decisions: list[TriageDecision] = []
        self._active_filter: str = "ALL"
        self._worker: Optional[TaskWorker] = None
        self._jp_checker = JPChecker()
        self._jp_check_worker: TaskWorker | None = None
        self._jp_snapshot: QuriaConfig | None = None
        self._checking_config: QuriaConfig | None = None
        self._tl_worker: TaskWorker | None = None
        self._tl_snapshot: QuriaConfig | None = None
        self._tl_checking: QuriaConfig | None = None
        self._tl_checked: TranslationCheck | None = None
        self._startup_pending = True
        self._closing = False
        self._stale_galleries: set[str] = set()
        self._syncing_fields: bool = False
        self.qc_rows: list[dict[str, str]] = []
        self.qc_gallery_path: Optional[Path] = None
        self.qc_sheets_dir: Optional[Path] = None
        self._qc_cache: dict[str, dict[str, Any]] = {
            "name": {"rows": [], "gallery": None, "sheets_dir": None},
            "serif": {"rows": [], "gallery": None, "sheets_dir": None},
        }
        self.name_gallery_path: Optional[Path] = None
        self._drawer_width = 350

        self._build_ui()
        self.setStyleSheet(QURIA_STYLESHEET)

        initial_cfg = config_path if config_path is not None else (
            Path("config.json") if Path("config.json").is_file() else None
        )
        if initial_cfg is not None and initial_cfg.is_file():
            try:
                self.config = load_config(initial_cfg)
            except Exception as err:
                self._log(f"Could not load {initial_cfg}: {err}")
        self._populate_fields_from_config()
        self._switch_mode(self.config.active_module or "name")
        self.refresh_preflight()
        self._refresh_cli_strip()

    @property
    def active_module_id(self) -> str:
        return self.config.active_module if self.config.active_module in {"serif", "caravan"} else "name"

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 1. Header Bar with Branding & Mode Switcher (Name Active | Serif Active)
        header = QFrame()
        header.setObjectName("HeaderBar")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 10, 16, 10)

        brand_box = QVBoxLayout()
        brand_box.setSpacing(1)
        title_lbl = QLabel(APP_TITLE)
        title_lbl.setObjectName("BrandTitle")
        sub_lbl = QLabel(f"by {APP_AUTHOR}  •  v{__version__}")
        sub_lbl.setObjectName("BrandSubtitle")
        brand_box.addWidget(title_lbl)
        brand_box.addWidget(sub_lbl)
        header_layout.addLayout(brand_box)

        header_layout.addSpacing(24)

        mode_lbl = QLabel("Mode:")
        mode_lbl.setStyleSheet(f"color: {COLOR_MUTED}; font-weight: 600;")
        self.btn_mode_name = QPushButton("Name")
        self.btn_mode_name.setObjectName("ModeActive")
        self.btn_mode_name.clicked.connect(lambda: self._switch_mode("name"))
        self.btn_mode_serif = QPushButton("Serif")
        self.btn_mode_serif.setObjectName("ModeInactive")
        self.btn_mode_serif.clicked.connect(lambda: self._switch_mode("serif"))
        self.btn_mode_caravan = QPushButton("Caravan")
        self.btn_mode_caravan.clicked.connect(lambda: self._switch_mode("caravan"))
        header_layout.addWidget(mode_lbl)
        header_layout.addWidget(self.btn_mode_name)
        header_layout.addWidget(self.btn_mode_serif)
        header_layout.addWidget(self.btn_mode_caravan)

        self.btn_toggle_drawer = QPushButton("Hide Sources")
        self.btn_toggle_drawer.setCheckable(True)
        self.btn_toggle_drawer.setChecked(True)
        self.btn_toggle_drawer.clicked.connect(self._toggle_sources_drawer)
        header_layout.addWidget(self.btn_toggle_drawer)
        header_layout.addStretch(1)

        self.preflight_pill = QLabel("Preflight: Checking...")
        self.preflight_pill.setStyleSheet(
            "padding: 4px 10px; border-radius: 10px; background: #1E2737; font-weight: 600;"
        )
        header_layout.addWidget(self.preflight_pill)

        btn_load_cfg = QPushButton("Open config.json")
        btn_load_cfg.clicked.connect(self._open_config_dialog)
        self.btn_save_cfg = QPushButton("Save config.json")
        self.btn_save_cfg.clicked.connect(self._save_config_dialog)
        btn_init_cfg = QPushButton("Init Default")
        btn_init_cfg.clicked.connect(self._init_config_dialog)
        header_layout.addWidget(btn_load_cfg)
        header_layout.addWidget(self.btn_save_cfg)
        header_layout.addWidget(btn_init_cfg)

        main_layout.addWidget(header)
        self.jp_bar = JPSourceBar()
        self.jp_bar.switch_db.clicked.connect(self._switch_to_kyouka_db)
        self.jp_bar.use_detected.clicked.connect(self._use_detected_kyouka)
        self.jp_bar.check.clicked.connect(self._check_jp)
        self.jp_bar.update_sources.clicked.connect(self._update_jp)
        main_layout.addWidget(self.jp_bar)

        # 2. Main Splitter (Left Config Drawer | Center Active Workspace)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(8)
        self.workspace_splitter = splitter
        splitter.setChildrenCollapsible(False)

        # Left Panel (Scrollable Sources & Outputs)
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setMinimumWidth(180)
        left_scroll.setMaximumWidth(560)
        self.sources_drawer = left_scroll
        left_scroll.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        left_container = QWidget()
        left_layout = QVBoxLayout(left_container)
        left_layout.setContentsMargins(12, 10, 10, 10)
        left_layout.setSpacing(8)

        src_group = QGroupBox("Movable Sources & CDN")
        src_l = QVBoxLayout(src_group)
        self.row_master_db = SourcePickerRow("Master DB (SQLite)", file_filter="SQLite DB (*.db *.sqlite *.sqlite3);;All (*.*)")
        self.row_caravan_db = SourcePickerRow(
            "Caravan JP DB", show_cdn=False, file_filter="SQLite DB (*.db *.sqlite *.sqlite3);;All (*.*)"
        )
        self.row_caravan_db.local_edit.setPlaceholderText("Auto · master_cdb_derived.db beside Master DB")
        self.row_caravan_font = SourcePickerRow(
            "Caravan Font", show_cdn=False, file_filter="Fonts (*.ttf *.otf *.ttc);;All (*.*)"
        )
        self.row_caravan_font.local_edit.setPlaceholderText("Auto · rounded heavy sans")
        self.row_jp_dir = SourcePickerRow("Datamine root (JP)", is_dir=True)
        self.row_global_datamine = SourcePickerRow("Global original (EN)", is_dir=True, show_cdn=False)
        self.row_global_datamine.local_edit.setPlaceholderText("Optional: en_texture/unit")
        self.row_name_dict = SourcePickerRow("1_Names.txt Dictionary", file_filter="Text Files (*.txt);;All (*.*)")
        self.row_va_dict = SourcePickerRow("2_Voice Actress.txt Dictionary", file_filter="Text Files (*.txt);;All (*.*)")
        self.row_unit_fb = SourcePickerRow("unit_names.txt Fallback", file_filter="Text Files (*.txt);;All (*.*)")
        self.row_overrides = SourcePickerRow("name_overrides.json", show_cdn=False, file_filter="JSON (*.json);;All (*.*)")
        self.row_serif_dict = SourcePickerRow(
            "Serif Dictionary (.csv/.tsv/.txt/.json)",
            file_filter="Serif Dicts (*.csv *.tsv *.txt *.json);;All (*.*)",
        )
        self.row_serif_overrides = SourcePickerRow(
            "serif_overrides.json", show_cdn=False, file_filter="JSON (*.json);;All (*.*)"
        )
        self.row_char_text_dir = SourcePickerRow("Text/Character/ Dir (Optional)", is_dir=True, show_cdn=False)
        self.row_font = SourcePickerRow("Draft Font Override (.ttf/.otf)", show_cdn=False, file_filter="Fonts (*.ttf *.otf);;All (*.*)")
        self.row_serif_font = SourcePickerRow(
            "Serif Font Override (.ttf/.otf/.ttc)",
            show_cdn=False,
            file_filter="Fonts (*.ttf *.otf *.ttc);;All (*.*)",
        )
        self.row_serif_qc_samples = SourcePickerRow(
            "Serif QC Samples (.csv/.json)",
            show_cdn=False,
            file_filter="QC Samples (*.csv *.tsv *.json);;All (*.*)",
        )

        for row in (
            self.row_master_db,
            self.row_caravan_db,
            self.row_caravan_font,
            self.row_jp_dir,
            self.row_global_datamine,
            self.row_name_dict,
            self.row_va_dict,
            self.row_unit_fb,
            self.row_overrides,
            self.row_serif_dict,
            self.row_serif_overrides,
            self.row_char_text_dir,
            self.row_font,
            self.row_serif_font,
            self.row_serif_qc_samples,
        ):
            row.changed.connect(self._on_config_edited)
            src_l.addWidget(row)
        left_layout.addWidget(src_group)

        self.kyouka_settings = KyoukaSettings()
        self.kyouka_settings.changed.connect(self._sync_config_from_fields)
        left_layout.addWidget(self.kyouka_settings)
        self.tl_settings = TranslationSettings()
        self.tl_settings.changed.connect(self._sync_config_from_fields)
        left_layout.addWidget(self.tl_settings)

        out_group = QGroupBox("Outputs & Protected Folders")
        out_l = QVBoxLayout(out_group)
        self.row_en_dir = SourcePickerRow("Translation repository root", is_dir=True, show_cdn=False)
        self.row_work_dir = SourcePickerRow("Name work dir (Serif / Caravan auto)", is_dir=True, show_cdn=False)
        self.row_en_dir.changed.connect(self._on_config_edited)
        self.row_work_dir.changed.connect(self._on_config_edited)
        out_l.addWidget(self.row_en_dir)
        out_l.addWidget(self.row_work_dir)
        self.resolved_paths_lbl = QLabel("Resolved module paths")
        self.resolved_paths_lbl.setWordWrap(True)
        self.resolved_paths_lbl.setStyleSheet(f"color: {COLOR_MUTED}; font-size: 11px;")
        out_l.addWidget(self.resolved_paths_lbl)

        self.lock_global_lbl = QLabel("🔒 Global/ — Read-Only (run) • Add-Only (promote)")
        self.lock_global_lbl.setObjectName("LockBadge")
        self.lock_global_lbl.setWordWrap(True)
        self.lock_manual_lbl = QLabel("🔒 Manual/ — Strictly Read-Only (all ops)")
        self.lock_manual_lbl.setObjectName("LockBadge")
        self.lock_manual_lbl.setWordWrap(True)
        out_l.addWidget(self.lock_global_lbl)
        out_l.addWidget(self.lock_manual_lbl)
        left_layout.addWidget(out_group)

        opt_group = QGroupBox("Pipeline Options")
        opt_l = QVBoxLayout(opt_group)
        self.chk_apply_stage = QCheckBox("Stage exact matches")
        self.chk_apply_stage.setChecked(True)
        self.chk_recolor = QCheckBox("Generate LUT recolors")
        self.chk_recolor.setChecked(True)
        self.chk_drafts = QCheckBox("Render Name + VA drafts")
        self.chk_drafts.setChecked(True)
        self.chk_pad = QCheckBox("Pad 256×128 → 512×128")
        self.chk_pad.setChecked(True)
        self.chk_embed_html = QCheckBox("Embed PNGs in portable HTML")
        self.chk_embed_html.setChecked(True)
        for chk in (self.chk_apply_stage, self.chk_recolor, self.chk_drafts, self.chk_pad, self.chk_embed_html):
            chk.stateChanged.connect(self._on_config_edited)
            opt_l.addWidget(chk)
        left_layout.addWidget(opt_group)
        left_layout.addStretch(1)

        left_scroll.setWidget(left_container)
        splitter.addWidget(left_scroll)

        # Shared Pipeline + QC workspace tabs
        self.name_tabs = QTabWidget()
        self.name_tabs.addTab(self._build_pipeline_workspace(), "Name Pipeline")
        self.name_tabs.addTab(self._build_qc_workspace(), "Quality Control (QC)")
        self.name_tabs.currentChanged.connect(lambda _idx: self._refresh_cli_strip())
        splitter.addWidget(self.name_tabs)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([350, 1030])

        main_layout.addWidget(splitter, 1)

        # 3. Bottom Equivalent CLI Strip & Progress/Log Footer
        bottom = QFrame()
        bottom.setStyleSheet("background-color: #141A25; border-top: 1px solid #2B364B;")
        bottom_l = QVBoxLayout(bottom)
        bottom_l.setContentsMargins(12, 8, 12, 8)
        bottom_l.setSpacing(6)

        cli_row = QHBoxLayout()
        cli_lbl = QLabel("Equivalent CLI:")
        cli_lbl.setStyleSheet(f"color: {COLOR_MUTED}; font-weight: 600;")
        self.cli_strip = QLineEdit()
        self.cli_strip.setObjectName("CliStrip")
        self.cli_strip.setReadOnly(True)
        btn_copy_cli = QPushButton("Copy CLI")
        btn_copy_cli.clicked.connect(self._copy_cli_to_clipboard)
        cli_row.addWidget(cli_lbl)
        cli_row.addWidget(self.cli_strip, 1)
        cli_row.addWidget(btn_copy_cli)
        bottom_l.addLayout(cli_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Idle")
        bottom_l.addWidget(self.progress_bar)

        self.log_console = QPlainTextEdit()
        self.log_console.setReadOnly(True)
        self.log_console.setMaximumHeight(92)
        self.log_console.hide()
        log_toggle = QPushButton("Activity log")
        log_toggle.setCheckable(True)
        log_toggle.toggled.connect(self.log_console.setVisible)
        cli_row.addWidget(log_toggle)
        self.log_console.setPlaceholderText("Activity log...")
        bottom_l.addWidget(self.log_console)

        main_layout.addWidget(bottom)

    def _toggle_sources_drawer(self, visible: bool) -> None:
        if not visible:
            self._drawer_width = max(180, self.sources_drawer.width())
            self.sources_drawer.hide()
        else:
            self.sources_drawer.show()
            total = max(self.workspace_splitter.width(), self._drawer_width + 300)
            self.workspace_splitter.setSizes([self._drawer_width, total - self._drawer_width])
        self.btn_toggle_drawer.setText("Hide Sources" if visible else "Show Sources")

    def _build_pipeline_workspace(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        # Action Toolbar
        actions = QGridLayout()
        self.btn_preflight = QPushButton("Preflight Check")
        self.btn_preflight.clicked.connect(self.refresh_preflight)

        self.btn_run = QPushButton("▶ Run Pipeline")
        self.btn_run.setObjectName("PrimaryBtn")
        self.btn_run.clicked.connect(self._run_pipeline_async)

        self.btn_validate = QPushButton("QA Validate")
        self.btn_validate.clicked.connect(self._run_validate_async)

        self.btn_promote_all = QPushButton("Promote All Approved")
        self.btn_promote_all.setObjectName("PinkBtn")
        self.btn_promote_all.clicked.connect(self._run_promote_all_async)

        self.btn_export_html = QPushButton("Export Self-Contained HTML")
        self.btn_export_html.setObjectName("PrimaryBtn")
        self.btn_export_html.clicked.connect(lambda: self._run_export_html_async(embed=True))

        self.btn_export_light_html = QPushButton("Rebuild Relative HTML")
        self.btn_export_light_html.clicked.connect(lambda: self._run_export_html_async(embed=False))

        self.btn_open_name_html = QPushButton("Open Gallery")
        self.btn_open_name_html.setEnabled(False)
        self.btn_open_name_html.clicked.connect(lambda: self._open_report(self.name_gallery_path))
        self.btn_run_quality_control = QPushButton("Run Quality Control (QC)")
        self.btn_run_quality_control.setObjectName("PrimaryBtn")
        self.btn_run_quality_control.setToolTip("Render every original Global Name + VA from scratch and generate comparison HTML.")
        self.btn_run_quality_control.clicked.connect(self._run_quality_control_all)
        for index, btn in enumerate((
            self.btn_preflight, self.btn_run, self.btn_validate, self.btn_promote_all,
            self.btn_export_html, self.btn_export_light_html, self.btn_open_name_html,
            self.btn_run_quality_control,
        )):
            actions.addWidget(btn, index // 4, index % 4)
        layout.addLayout(actions)

        mode_row = QHBoxLayout()
        self.mode_label = QLabel("Classification:")
        mode_row.addWidget(self.mode_label)
        self.reference_mode_combo = QComboBox()
        self.reference_mode_combo.addItem("Auto (Global source)", "auto")
        self.reference_mode_combo.addItem("Reference audit (all IDs)", "reference")
        self.reference_mode_combo.addItem("Incremental (missing only)", "incremental")
        self.reference_mode_combo.setToolTip("Reference audit classifies all JP IDs; Existing is only used in incremental mode.")
        self.reference_mode_combo.currentIndexChanged.connect(self._on_config_edited)
        mode_row.addWidget(self.reference_mode_combo)
        self.reference_status_lbl = QLabel("")
        self.reference_status_lbl.setWordWrap(True)
        mode_row.addWidget(self.reference_status_lbl, 1)
        self.btn_serif_ocr = QPushButton("Run Local OCR")
        self.btn_serif_ocr.setToolTip("Transcribe all unmapped banners missing JP into the Serif dictionary.")
        self.btn_serif_ocr.clicked.connect(self._run_serif_ocr)
        mode_row.addWidget(self.btn_serif_ocr)
        layout.addLayout(mode_row)

        self.tl_bar = QWidget()
        tl_row = QHBoxLayout(self.tl_bar)
        tl_row.setContentsMargins(0, 0, 0, 0)
        self.btn_tl_request = QPushButton("Request Translation (GitHub MCP)")
        self.btn_tl_request.clicked.connect(lambda: self._request_tl())
        self.btn_tl_check = QPushButton("Check GitHub TL")
        self.btn_tl_check.clicked.connect(self._check_tl)
        self.btn_tl_import = QPushButton()
        self.btn_tl_import.setObjectName("PrimaryBtn")
        self.btn_tl_import.clicked.connect(self._import_tl)
        self.btn_tl_import.hide()
        self.btn_tl_local = QPushButton("Import CSV…")
        self.btn_tl_local.clicked.connect(self._pick_tl_csv)
        self.tl_status = QLabel()
        self.tl_status.setWordWrap(True)
        for btn in (self.btn_tl_request, self.btn_tl_check, self.btn_tl_local, self.btn_tl_import):
            tl_row.addWidget(btn)
        tl_row.addWidget(self.tl_status, 1)
        layout.addWidget(self.tl_bar)

        # Triage Summary Badges + Search
        self.badges_row = QGridLayout()
        self.badge_buttons: dict[str, SummaryBadgeButton] = {}
        for key, label in (
            ("ALL", "All"),
            (BUCKET_EXACT_MATCH, "Exact Match"),
            (BUCKET_NEEDS_RECOLOR, "Needs Recolor"),
            ("DRAFT_RENDERED", "Drafts"),
            (BUCKET_MISSING_MASTER, "Missing Master"),
            ("UNMAPPED_JP", "Unmapped JP"),
            (BUCKET_SPECIAL_STYLE, "None / skipped"),
            (BUCKET_EXISTING, "Existing"),
            ("PADDED", "Padded"),
            ("DIMENSION_MISMATCH", "Dim Mismatch"),
            ("TWO_LINE", "Suspected two-line"),
            ("SQUEEZE", "Squeezed"),
            ("OVER_LIMIT_PROPOSAL", "Over-limit"),
        ):
            btn = SummaryBadgeButton(key, label, self._set_bucket_filter)
            if key == "OVER_LIMIT_PROPOSAL":
                btn.setStyleSheet("QPushButton { color: #ffffff; background: #991b1b; border: 1px solid #ef4444; }")
            self.badge_buttons[key] = btn

        self.badge_buttons["ALL"].set_active(True)
        self.search_input = QLineEdit()
        self.search_input.setAcceptDrops(False)
        self.search_input.setPlaceholderText("Filter ID, EN/JP name, VA, folder...")
        self.search_input.setMinimumWidth(120)
        self.search_input.textChanged.connect(self._apply_table_filter)
        mode_row.addWidget(self.search_input, 1)
        layout.addLayout(self.badges_row)

        # Vertical Splitter: Triage Table | Live Checkerboard Preview
        vsplit = QSplitter(Qt.Orientation.Vertical)

        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(
            ["ID", "Recipe", "EN Name", "JP Name", "Style", "Size", "VA (EN)", "Folder", "Active EN"]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._on_row_selected)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._pipeline_menu)
        vsplit.addWidget(self.table)

        # Checkerboard Preview Pane (Horizontal in Name mode, Stacked Wide in Serif mode)
        self.preview_group = QGroupBox("Live Side-by-Side Checkerboard Preview (JP vs EN)")
        prev_l = QVBoxLayout(self.preview_group)

        meta_row = QHBoxLayout()
        self.preview_meta_lbl = QLabel("Select a texture row to inspect JP vs EN transparency, glow, and metadata.")
        self.preview_meta_lbl.setWordWrap(True)
        self.preview_meta_lbl.setStyleSheet(f"color: {COLOR_MUTED};")
        meta_row.addWidget(self.preview_meta_lbl, 1)

        for zoom_label, mode in (("Fit", "fit"), ("1x", "1x"), ("2x", "2x")):
            zbtn = QPushButton(zoom_label)
            zbtn.setFixedWidth(40)
            zbtn.clicked.connect(lambda _=False, m=mode: self._set_preview_zoom(m))
            meta_row.addWidget(zbtn)
        prev_l.addLayout(meta_row)

        compare_scroll = QScrollArea()
        compare_scroll.setWidgetResizable(True)
        compare_scroll.setFrameShape(QFrame.Shape.NoFrame)
        compare_container = QWidget()
        self.compare_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, compare_container)
        self.compare_layout.setContentsMargins(0, 0, 0, 0)
        self.compare_layout.setSpacing(6)

        def _make_preview_slot(title_text: str, placeholder: str, color: str) -> tuple[QWidget, QLabel, CheckerboardImageWidget]:
            slot = QWidget()
            slot_l = QVBoxLayout(slot)
            slot_l.setContentsMargins(0, 0, 0, 0)
            slot_l.setSpacing(3)
            lbl = QLabel(title_text)
            lbl.setStyleSheet(f"color: {color}; font-weight: 600;")
            viewer = CheckerboardImageWidget(placeholder)
            slot_l.addWidget(lbl)
            slot_l.addWidget(viewer, 1)
            return slot, lbl, viewer

        self.jp_preview_slot, self.jp_preview_title, self.preview_jp = _make_preview_slot(
            "JP Datamine Source", "No JP preview", COLOR_MUTED
        )
        self.ref_preview_slot, self.ref_preview_title, self.preview_ref = _make_preview_slot(
            "Global Datamine", "No Global Datamine", COLOR_PINK
        )
        self.existing_preview_slot, self.existing_preview_title, self.preview_existing = _make_preview_slot(
            "Existing", "No Existing patch", "#93c5fd"
        )
        self.en_preview_slot, self.en_preview_title, self.preview_en = _make_preview_slot(
            "EN Staged / Reference", "No EN asset yet", COLOR_GOLD
        )
        self.ref_preview_slot.hide()
        self.existing_preview_slot.hide()

        self.compare_layout.addWidget(self.jp_preview_slot, 1)
        self.compare_layout.addWidget(self.ref_preview_slot, 1)
        self.compare_layout.addWidget(self.existing_preview_slot, 1)
        self.compare_layout.addWidget(self.en_preview_slot, 1)
        compare_scroll.setWidget(compare_container)
        prev_l.addWidget(compare_scroll, 1)

        review_btns = QHBoxLayout()
        self.btn_approve_one = QPushButton("Approve & Promote Selected")
        self.btn_approve_one.setObjectName("PrimaryBtn")
        self.btn_approve_one.setEnabled(False)
        self.btn_approve_one.clicked.connect(self._approve_selected_item)

        self.btn_reject_one = QPushButton("Reject Staged File")
        self.btn_reject_one.setEnabled(False)
        self.btn_reject_one.clicked.connect(self._reject_selected_item)

        self.btn_add_override = QPushButton("Add JP → EN Override…")
        self.btn_add_override.setObjectName("PinkBtn")
        self.btn_add_override.setEnabled(False)
        self.btn_add_override.clicked.connect(self._add_override_for_selected)

        review_btns.addWidget(self.btn_approve_one)
        review_btns.addWidget(self.btn_reject_one)
        review_btns.addWidget(self.btn_add_override)
        review_btns.addStretch(1)
        prev_l.addLayout(review_btns)

        vsplit.addWidget(self.preview_group)
        vsplit.setSizes([340, 290])
        layout.addWidget(vsplit, 1)
        return panel

    def _build_qc_workspace(self) -> QWidget:
        """Independent official-vs-Quria Name/VA or Serif calibration comparison, never a promotion."""
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 10, 12, 10)
        self.qc_notice_lbl = QLabel(
            "RENDERER BENCHMARK: independently generate Name + VA for the same original Global IDs "
            "and compare at identical dimensions. No exact-copy or recolor, no pipeline required. "
            "Repeat after renderer changes; each completed run is saved for comparison. "
            "Repository Global is used only as a labelled fallback. No active assets are modified."
        )
        self.qc_notice_lbl.setWordWrap(True)
        layout.addWidget(self.qc_notice_lbl)

        controls = QHBoxLayout()
        self.qc_id_filter = QLineEdit()
        self.qc_id_filter.setAcceptDrops(False)
        self.qc_id_filter.setPlaceholderText("Optional IDs, e.g. 1070,1182; blank = all official")
        self.qc_id_filter.textChanged.connect(self._refresh_cli_strip)
        self.btn_qc_generate = QPushButton("Generate / Regenerate QC + HTML")
        self.btn_qc_generate.setObjectName("PrimaryBtn")
        self.btn_qc_generate.clicked.connect(self._generate_qc_async)
        controls.addWidget(self.qc_id_filter, 1)
        controls.addWidget(self.btn_qc_generate)
        self.btn_qc_open_html = QPushButton("Open QC HTML")
        self.btn_qc_open_html.setEnabled(False)
        self.btn_qc_open_html.clicked.connect(self._open_qc_html)
        controls.addWidget(self.btn_qc_open_html)
        self.btn_qc_open_sheets = QPushButton("Open Contact Sheets")
        self.btn_qc_open_sheets.setEnabled(False)
        self.btn_qc_open_sheets.setVisible(False)
        self.btn_qc_open_sheets.clicked.connect(self._open_qc_sheets)
        controls.addWidget(self.btn_qc_open_sheets)
        self.btn_qc_history = QPushButton("QC History")
        self.btn_qc_history.clicked.connect(self._open_qc_history)
        controls.addWidget(self.btn_qc_history)
        layout.addLayout(controls)

        self.qc_table = QTableWidget(0, 8)
        self.qc_table.setHorizontalHeaderLabels(["ID", "Name", "VA", "Style", "Status", "Decision", "Alpha IoU %", "Pixel MAE %"])
        self.qc_table.setAlternatingRowColors(True)
        self.qc_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.qc_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.qc_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.qc_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.qc_table.itemSelectionChanged.connect(self._on_qc_row_selected)
        self.qc_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.qc_table.customContextMenuRequested.connect(self._qc_menu)

        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.qc_table)
        self.qc_previews_group = QGroupBox("Same-ID comparison (transparent checkerboard)")
        preview_layout = QVBoxLayout(self.qc_previews_group)
        self.qc_preview_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight)

        self.qc_jp_slot = QWidget()
        jp_l = QVBoxLayout(self.qc_jp_slot)
        jp_l.setContentsMargins(0, 0, 0, 0)
        self.qc_jp_label = QLabel("JP Datamine")
        jp_l.addWidget(self.qc_jp_label)
        self.qc_jp_preview = CheckerboardImageWidget("No JP Datamine")
        jp_l.addWidget(self.qc_jp_preview, 1)
        self.qc_jp_slot.hide()

        self.qc_official_slot = QWidget()
        left = QVBoxLayout(self.qc_official_slot)
        left.setContentsMargins(0, 0, 0, 0)
        self.qc_reference_label = QLabel("Original Global / labelled fallback")
        left.addWidget(self.qc_reference_label)
        self.qc_official_preview = CheckerboardImageWidget("Select a QC row")
        left.addWidget(self.qc_official_preview, 1)

        self.qc_candidate_slot = QWidget()
        right = QVBoxLayout(self.qc_candidate_slot)
        right.setContentsMargins(0, 0, 0, 0)
        self.qc_candidate_label = QLabel("Quria freshly rendered candidate")
        right.addWidget(self.qc_candidate_label)
        self.qc_candidate_preview = CheckerboardImageWidget("Generate QC first")
        right.addWidget(self.qc_candidate_preview, 1)

        self.qc_preview_layout.addWidget(self.qc_jp_slot, 1)
        self.qc_preview_layout.addWidget(self.qc_official_slot, 1)
        self.qc_preview_layout.addWidget(self.qc_candidate_slot, 1)
        preview_layout.addLayout(self.qc_preview_layout, 1)

        actions = QHBoxLayout()
        self.btn_qc_keep = QPushButton("Keep Official")
        self.btn_qc_keep.clicked.connect(lambda: self._set_qc_choice("KEEP"))
        self.btn_qc_propose = QPushButton("Propose Quria Replacement")
        self.btn_qc_propose.setObjectName("PinkBtn")
        self.btn_qc_propose.clicked.connect(lambda: self._set_qc_choice("PROPOSE_QURIA"))
        self.btn_qc_keep.setEnabled(False)
        self.btn_qc_propose.setEnabled(False)
        actions.addWidget(self.btn_qc_keep)
        actions.addWidget(self.btn_qc_propose)
        actions.addStretch(1)
        preview_layout.addLayout(actions)
        self.qc_status_lbl = QLabel("QC has not been generated.")
        preview_layout.addWidget(self.qc_status_lbl)
        split.addWidget(self.qc_previews_group)
        split.setSizes([300, 300])
        layout.addWidget(split, 1)
        return panel

    def _run_quality_control_all(self) -> None:
        self.name_tabs.setCurrentIndex(1)
        self.qc_id_filter.clear()
        self._generate_qc_async()

    def _open_qc_history(self) -> None:
        root = self.config.work_path_for(self.active_module_id) / "reports" / "QC" / "runs"
        if not root.is_dir():
            QMessageBox.information(self, "QC History", "Generate a QC run first.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(root.resolve())))

    def _open_qc_sheets(self) -> None:
        if self.qc_sheets_dir is None or not self.qc_sheets_dir.is_dir():
            QMessageBox.information(self, "Contact Sheets", "Generate Serif QC first.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.qc_sheets_dir.resolve())))

    def _generate_qc_async(self) -> None:
        if self._syncing_jp:
            return
        self._sync_config_from_fields()
        raw = self.qc_id_filter.text().strip()
        cfg = deepcopy(self.config)
        embed_images = self.chk_embed_html.isChecked()
        self.btn_qc_keep.setEnabled(False)
        self.btn_qc_propose.setEnabled(False)

        if self.active_module_id == "serif":
            tokens = parse_serif_qc_filters(raw)
            module = self.registry.get("serif")
            assert isinstance(module, SerifTextureModule)
            self._start_worker(
                "serif_qc",
                lambda: build_serif_qc(
                    cfg,
                    module._resolve_inputs(
                        cfg,
                        allow_network=True,
                        require_jp=False,
                        require_db=False,
                    ),
                    qc_ids=tokens or None,
                    embed_images=embed_images,
                ),
            )
            return

        ids = None
        if raw:
            try:
                ids = {int(token.strip()) for token in raw.split(",")}
                if not ids or any(value <= 0 for value in ids):
                    raise ValueError()
            except ValueError:
                QMessageBox.warning(self, "QC ID filter", "Enter comma-separated positive numeric IDs.")
                return
        module = self.registry.get("name")
        assert isinstance(module, NameTextureModule)
        self._start_worker(
            "name_qc",
            lambda: build_name_qc(
                cfg,
                module._resolve_inputs(cfg, allow_network=True, require_jp=False),
                texture_ids=ids,
                embed_images=embed_images,
            ),
        )

    def _open_report(self, path: Optional[Path]) -> None:
        if path is None or not path.is_file():
            QMessageBox.warning(self, "HTML unavailable", "Generate the report first.")
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.resolve()))):
            QMessageBox.warning(self, "Open HTML failed", f"Open this file manually:\n{path}")

    def _show_report_dialog(self, title: str, path: Path, detail: str) -> None:
        dialog = QMessageBox(self)
        dialog.setWindowTitle(title)
        dialog.setIcon(QMessageBox.Icon.Information)
        dialog.setText(detail)
        dialog.setInformativeText(str(path))
        open_button = dialog.addButton("Open HTML", QMessageBox.ButtonRole.AcceptRole)
        dialog.addButton(QMessageBox.StandardButton.Close)
        dialog.setDefaultButton(open_button)
        dialog.exec()
        if dialog.clickedButton() == open_button:
            self._open_report(path)

    def _open_qc_html(self) -> None:
        self._open_report(self.qc_gallery_path)

    def _fill_qc_table(self) -> None:
        is_serif = self.active_module_id == "serif"
        self.qc_table.setRowCount(len(self.qc_rows))
        if is_serif:
            for i, record in enumerate(self.qc_rows):
                squash_disp = f"{float(record['scale_x']) * 100:.1f}%" if record.get("scale_x") else ""
                height_disp = f"{float(record['height_ratio']) * 100:.1f}%" if record.get("height_ratio") else ""
                glyph_disp = (
                    f"MISSING:{record['missing_glyphs']}"
                    if record.get("missing_glyphs")
                    else (f"FB:{record['fallback_fonts']}" if record.get("fallback_fonts") else "OK")
                )
                iou_mae = (
                    f"{record['alpha_iou_pct']}% / {record['pixel_mae_pct']}%"
                    if record.get("alpha_iou_pct")
                    else (record.get("metrics_note") or "")
                )
                for j, value in enumerate((
                    record.get("qc_key", ""),
                    record.get("entry_kind", ""),
                    record.get("character", ""),
                    record.get("dimensions", ""),
                    record.get("text_source", ""),
                    squash_disp,
                    height_disp,
                    glyph_disp,
                    record.get("status", ""),
                    record.get("selection", ""),
                    iou_mae,
                )):
                    self.qc_table.setItem(i, j, QTableWidgetItem(value))
            self.qc_status_lbl.setText(
                f"{len(self.qc_rows)} Serif QC item(s); inspect stacked native strips & contact sheets."
            )
        else:
            for i, record in enumerate(self.qc_rows):
                for j, value in enumerate((
                    record["texture_id"], record["display_name"], record["voice_en"],
                    record["target_style"], record["status"], record["selection"],
                    record.get("alpha_iou_pct", ""), record.get("pixel_mae_pct", ""),
                )):
                    self.qc_table.setItem(i, j, QTableWidgetItem(value))
            self.qc_status_lbl.setText(f"{len(self.qc_rows)} reference IDs; metrics describe differences, not visual approval.")
        if self.qc_rows:
            self.qc_table.selectRow(0)
            self._on_qc_row_selected()
        else:
            self._on_qc_row_selected()

    def _qc_menu(self, pos: QPoint) -> None:
        row = self.qc_table.rowAt(pos.y())
        if not 0 <= row < len(self.qc_rows):
            return
        record = self.qc_rows[row]

        def source(*keys: str) -> Path | None:
            for key in keys:
                if record.get(key) and Path(record[key]).is_file():
                    return Path(record[key])
            return None

        menu = file_menu(self.qc_table, [
            ("JP Source", source("jp_path", "jp_snapshot")),
            ("Original EN", source("reference_path", "reference_snapshot")),
            ("Generated Candidate", source("candidate_path")),
        ])
        show_file_menu(menu, self.qc_table.viewport().mapToGlobal(pos))

    def _on_qc_row_selected(self) -> None:
        is_serif = self.active_module_id == "serif"
        row = self.qc_table.currentRow()
        if not (0 <= row < len(self.qc_rows)):
            self.qc_jp_preview.set_image_path(None)
            self.qc_jp_slot.hide()
            self.qc_official_preview.set_image_path(None)
            self.qc_candidate_preview.set_image_path(None)
            self.qc_official_slot.setVisible(not is_serif)
            self.btn_qc_keep.setEnabled(False)
            self.btn_qc_propose.setEnabled(False)
            return
        record = self.qc_rows[row]
        candidate = Path(record["candidate_path"]) if record.get("candidate_path") else None
        if is_serif:
            jp_snap = Path(record["jp_snapshot"]) if record.get("jp_snapshot") else None
            if jp_snap is not None and jp_snap.is_file():
                self.qc_jp_label.setText(f"JP Datamine ({record.get('dimensions', '')})")
                if not self.qc_jp_preview.set_image_path(jp_snap) and record.get("jp_path"):
                    self.jp_bar.inspect_failure(self.config, Path(record["jp_path"]))
                self.qc_jp_slot.show()
            else:
                self.qc_jp_preview.set_image_path(None)
                self.qc_jp_slot.hide()

            ref_snap = Path(record["reference_snapshot"]) if record.get("reference_snapshot") else None
            if record.get("entry_kind") == "PAIRED_OFFICIAL" and ref_snap is not None and ref_snap.is_file():
                self.qc_reference_label.setText(
                    f"Official EN ({record.get('reference_origin', '')}) — {record.get('reference_dimensions', '')}"
                )
                self.qc_official_preview.set_image_path(ref_snap)
                self.qc_official_slot.show()
            else:
                self.qc_official_preview.set_image_path(None)
                self.qc_official_slot.hide()

            self.qc_candidate_label.setText(
                f"Quria Synthetic Candidate ({record.get('dimensions', '')}) • "
                f"Ink {record.get('ink_fill_pct', '-')}% • {record.get('en_text', '')[:70]}"
            )
            self.qc_candidate_preview.set_image_path(candidate)
            self.btn_qc_keep.setEnabled(True)
            self.btn_qc_propose.setEnabled(bool(candidate and candidate.is_file()))
            return

        self.qc_jp_preview.set_image_path(None)
        self.qc_jp_slot.hide()
        self.qc_official_slot.show()
        reference = Path(record.get("reference_snapshot") or record["reference_path"])
        self.qc_reference_label.setText("Original Global datamine" if record.get("reference_origin") == "EXTERNAL_GLOBAL"
                                        else "Repository Global fallback (may be edited)")
        self.qc_official_preview.set_image_path(reference)
        self.qc_candidate_label.setText("Quria freshly rendered candidate")
        self.qc_candidate_preview.set_image_path(candidate)
        self.btn_qc_keep.setEnabled(True)
        self.btn_qc_propose.setEnabled(record["status"] == "RENDERED")

    def _set_qc_choice(self, choice: str) -> None:
        if self._worker is not None:
            return
        row = self.qc_table.currentRow()
        if not (0 <= row < len(self.qc_rows)):
            return
        record = self.qc_rows[row]
        if self.active_module_id == "serif":
            qc_key = record["qc_key"]
            try:
                path = set_serif_qc_selection(
                    self.config,
                    qc_key,
                    choice,
                    embed_images=self.chk_embed_html.isChecked(),
                )
            except Exception as err:
                QMessageBox.critical(self, "QC decision failed", str(err))
                return
            record["selection"] = choice
            self.qc_table.item(row, 9).setText(choice)
            self._log(f"Serif QC {qc_key}: {choice} recorded at {path} (no active files touched).")
            return

        try:
            path = set_qc_selection(self.config, int(record["texture_id"]), choice)
        except Exception as err:
            QMessageBox.critical(self, "QC decision failed", str(err))
            return
        record["selection"] = choice
        self.qc_table.item(row, 5).setText(choice)
        self._log(f"QC {record['texture_id']}: {choice} recorded at {path} (no active files touched).")

    def _apply_mode_ui(self) -> None:
        is_serif = self.active_module_id == "serif"
        is_caravan = self.active_module_id == "caravan"
        is_name = self.active_module_id == "name"

        self.btn_mode_caravan.setObjectName("ModeActive" if is_caravan else "ModeInactive")
        self.btn_mode_name.setObjectName("ModeActive" if is_name else "ModeInactive")
        self.btn_mode_serif.setObjectName("ModeActive" if is_serif else "ModeInactive")
        for btn in (self.btn_mode_name, self.btn_mode_serif, self.btn_mode_caravan):
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        # Show module-relevant source rows
        self.row_va_dict.setVisible(is_name)
        self.row_unit_fb.setVisible(not is_serif)
        self.row_overrides.setVisible(not is_serif)
        self.row_caravan_db.setVisible(is_caravan)
        self.row_caravan_font.setVisible(is_caravan)
        for widget in (self.jp_bar, self.kyouka_settings, self.row_master_db, self.row_font,
                       self.row_global_datamine, self.lock_global_lbl, self.chk_pad, self.chk_drafts,
                       self.mode_label, self.reference_mode_combo, self.btn_reject_one, self.btn_add_override):
            widget.setVisible(not is_caravan)
        self.btn_promote_all.setText("Promote Visible Drafts…" if is_caravan else "Promote All Approved")
        self.row_serif_dict.setVisible(is_serif)
        self.row_serif_overrides.setVisible(is_serif)
        self.row_char_text_dir.setVisible(is_serif)
        self.row_serif_font.setVisible(is_serif)
        self.row_serif_qc_samples.setVisible(is_serif)

        # Show module-relevant pipeline options
        self.chk_apply_stage.setVisible(is_name)
        self.chk_recolor.setVisible(is_name)
        self.chk_drafts.setText(
            "Render Calibrated Serif Drafts (reports/Draft_Rendered/)"
            if is_serif
            else "Render Round 6A Two-Line Drafts (excl. 1185)"
        )

        self.name_tabs.setCurrentIndex(0)
        self.name_tabs.setTabText(0, f"{self.active_module_id.title()} Pipeline")
        self.name_tabs.setTabVisible(1, not is_caravan)
        self.btn_serif_ocr.setVisible(is_serif)
        self.tl_settings.setVisible(is_serif)
        self.tl_bar.setVisible(is_serif)
        self.btn_run_quality_control.setVisible(not is_caravan)
        self.btn_run_quality_control.setToolTip(
            "Render paired official EN and synthetic Serif QC probes + 1:1 stacked contact sheets."
            if is_serif
            else "Render every original Global Name + VA from scratch and generate comparison HTML."
        )
        self.qc_notice_lbl.setText(
            "SERIF CALIBRATION BENCHMARK: compare JP Datamine, Official Crunchyroll/Global EN (when paired), "
            "and Quria synthetic Serif renders at 1:1 native width with ink density & symbol fallback telemetry. "
            "No active assets are modified."
            if is_serif
            else "RENDERER BENCHMARK: independently generate Name + VA for the same original Global IDs "
            "and compare at identical dimensions. No exact-copy or recolor, no pipeline required. "
            "Repeat after renderer changes; each completed run is saved for comparison. "
            "Repository Global is used only as a labelled fallback. No active assets are modified."
        )
        self.qc_id_filter.setPlaceholderText(
            "Optional IDs/keys, e.g. 114301,114301_04,111801_03,sample_512_short; blank = paired + probes"
            if is_serif
            else "Optional IDs, e.g. 1070,1182; blank = all official"
        )
        self.btn_qc_open_sheets.setVisible(is_serif)
        self.qc_preview_layout.setDirection(
            QBoxLayout.Direction.TopToBottom if is_serif else QBoxLayout.Direction.LeftToRight
        )
        self.qc_previews_group.setTitle(
            "Stacked Serif QC Comparison (JP Datamine -> Official EN -> Quria Candidate)"
            if is_serif
            else "Same-ID comparison (transparent checkerboard)"
        )
        self.qc_jp_preview.setMinimumSize(220, 48 if is_serif else 128)
        self.qc_official_preview.setMinimumSize(220, 48 if is_serif else 128)
        self.qc_candidate_preview.setMinimumSize(220, 48 if is_serif else 128)
        self.qc_table.setColumnCount(11 if is_serif else 8)
        self.qc_table.setHorizontalHeaderLabels(
            ["Key", "Kind", "Character", "Size", "Source", "Squash", "Height", "Glyphs", "Status", "Decision", "IoU / MAE"]
            if is_serif
            else ["ID", "Name", "VA", "Style", "Status", "Decision", "Alpha IoU %", "Pixel MAE %"]
        )
        qc_state = self._qc_cache["serif" if is_serif else "name"]
        self.qc_rows = list(qc_state["rows"])
        self.qc_gallery_path = qc_state["gallery"]
        self.qc_sheets_dir = qc_state["sheets_dir"]
        self.btn_qc_open_html.setEnabled(bool(self.qc_gallery_path and self.qc_gallery_path.is_file()))
        self.btn_qc_open_sheets.setEnabled(bool(self.qc_sheets_dir and self.qc_sheets_dir.is_dir()))
        self._fill_qc_table()

        self.name_gallery_path = (
            None if self.active_module_id in self._stale_galleries
            else self.config.work_path / "reports/gallery.html"
        )
        self.btn_open_name_html.setEnabled(bool(self.name_gallery_path and self.name_gallery_path.is_file()))
        self.table.setColumnCount(20 if is_serif else 9)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive if is_serif else QHeaderView.ResizeMode.Stretch)
        for col in ((0, 2, 4, 5, 6, 7, 8) if is_serif else (0, 4, 5)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.badge_buttons[BUCKET_SPECIAL_STYLE]._label = "Special Review" if is_serif else "None / skipped"
        visible_keys = [
            key for key in self.badge_buttons
            if (key != BUCKET_NEEDS_RECOLOR if is_serif else key not in self._serif_filters)
        ]
        if is_caravan:
            visible_keys = ["ALL", "DRAFT_RENDERED", BUCKET_EXISTING, "UNMAPPED_JP", BUCKET_SPECIAL_STYLE]
        columns = 6 if is_serif else (5 if is_caravan else 4)
        for btn in self.badge_buttons.values():
            self.badges_row.removeWidget(btn)
            btn.hide()
        for i, key in enumerate(visible_keys):
            self.badges_row.addWidget(self.badge_buttons[key], i // columns, i % columns)
            self.badge_buttons[key].show()
        self.badge_buttons["UNMAPPED_JP"]._label = "Unmapped Text" if is_serif else "Unmapped JP"

        # Table headers & search hint
        if is_serif:
            header.setSectionResizeMode(9, QHeaderView.ResizeMode.Stretch)
            header.setSectionResizeMode(19, QHeaderView.ResizeMode.ResizeToContents)
            self.table.setColumnWidth(10, 240)
            self.table.setColumnWidth(1, 110)
            self.table.setColumnWidth(3, 105)
            self.table.setHorizontalHeaderLabels(
                ["Unit ID", "Variant", "Bucket", "Character", "JP Size", "EN Size", "Fit", "Review", "Squash", "EN Serif", "JP Text", "Folder", "EN Source / Reference", "Active in Patch", "Raw / Visible Ink", "Proposal / Next Step", "Source Path", "Resize", "Height", "Limit"]
            )
            self.search_input.setPlaceholderText("Filter unit ID, variant, character, JP/EN serif...")
            self.preview_group.setTitle("Live Stacked Checkerboard Preview (JP → Global Datamine → Existing → Product)")
            self.compare_layout.setDirection(QBoxLayout.Direction.TopToBottom)
            self.jp_preview_title.setText("JP Datamine")
            self.preview_jp.setMinimumSize(220, 48)
            self.preview_ref.setMinimumSize(220, 48)
            self.preview_existing.setMinimumSize(220, 48)
            self.preview_en.setMinimumSize(220, 48)
            self.btn_add_override.setText("Add / Edit EN Serif Text…")
        else:
            self.table.setHorizontalHeaderLabels(
                ["ID", "Recipe", "EN Name", "JP Name", "Style", "Size", "VA (EN)", "Folder", "Active EN"]
            )
            self.search_input.setPlaceholderText("Filter ID, EN/JP name, VA, folder...")
            self.preview_group.setTitle("Live Side-by-Side Checkerboard Preview (JP vs EN)")
            self.compare_layout.setDirection(QBoxLayout.Direction.LeftToRight)
            self.jp_preview_title.setText("JP Datamine Source")
            self.ref_preview_slot.hide()
            self.existing_preview_slot.hide()
            self.en_preview_slot.show()
            self.preview_jp.setMinimumSize(220, 128)
            self.preview_en.setMinimumSize(220, 128)
            self.btn_add_override.setText("Add JP → EN Override…")
            if is_caravan:
                self.table.setHorizontalHeaderLabels(
                    ["Unit ID", "Status", "English", "JP Name", "Source", "Size", "Details", "Manual", "Installed"]
                )
                self.search_input.setPlaceholderText("Filter unit ID, English, JP name or status…")
                self.preview_group.setTitle("Caravan Preview · JP / English")

    def _switch_mode(self, module_id: str) -> None:
        key = module_id if module_id in {"serif", "caravan"} else "name"
        if key != self.config.active_module:
            self._sync_config_from_fields()
            self.config.active_module = key
            self.decisions = []
            self._active_filter = "ALL"
            self.search_input.clear()
        else:
            self.config.active_module = key

        self._apply_mode_ui()
        for key, badge in self.badge_buttons.items():
            badge.set_active(key == self._active_filter)
        self._update_badges_and_table()
        self.preview_jp.set_image_path(None)
        self.preview_ref.set_image_path(None)
        self.preview_existing.set_image_path(None)
        self.preview_en.set_image_path(None)
        self.ref_preview_slot.hide()
        self.existing_preview_slot.hide()
        self.en_preview_slot.show()
        self.refresh_preflight()
        self._refresh_cli_strip()

    def _populate_fields_from_config(self) -> None:
        # A newly opened config can already carry a different active module.
        self.decisions = []
        self._filtered_decisions = []
        self._active_filter = "ALL"
        self._saved_config = deepcopy(self.config)
        self._syncing_fields = True
        try:
            self._populate_sources()
        finally:
            self._syncing_fields = False

    def _populate_sources(self) -> None:
        self.kyouka_settings.populate(self.config.kyouka_sync)
        self.tl_settings.populate(self.config.github_tl)
        s = self.config.sources
        o = self.config.outputs
        opt = self.config.options
        self.row_caravan_db.set_values(s.caravan_db_path)
        self.row_caravan_font.set_values(s.caravan_font_path)
        self.row_master_db.set_values(s.master_db.local_path, s.master_db.cdn_url)
        self.row_jp_dir.set_values(s.jp_textures.local_path, s.jp_textures.cdn_url)
        self.row_global_datamine.set_values(s.global_datamine_root)
        self.reference_mode_combo.blockSignals(True)
        mode_index = self.reference_mode_combo.findData(opt.reference_mode)
        self.reference_mode_combo.setCurrentIndex(max(0, mode_index))
        self.reference_mode_combo.blockSignals(False)
        self.row_name_dict.set_values(s.name_dictionary.local_path, s.name_dictionary.cdn_url)
        self.row_va_dict.set_values(s.va_dictionary.local_path, s.va_dictionary.cdn_url)
        self.row_unit_fb.set_values(s.unit_names_fallback.local_path, s.unit_names_fallback.cdn_url)
        self.row_overrides.set_values(s.name_overrides)
        self.row_serif_dict.set_values(s.serif_dictionary.local_path, s.serif_dictionary.cdn_url)
        self.row_serif_overrides.set_values(s.serif_overrides)
        self.row_char_text_dir.set_values(s.character_text_dir.local_path)
        self.row_font.set_values(s.font_path)
        self.row_serif_font.set_values(s.serif_font_path)
        self.row_serif_qc_samples.set_values(s.serif_qc_samples)
        self.row_en_dir.set_values(o.active_en_dir)
        self.row_work_dir.set_values(o.work_dir)
        self.chk_pad.setChecked(opt.pad_canvas)
        self.chk_embed_html.setChecked(opt.embed_gallery_images)

    def _sync_config_from_fields(self) -> None:
        if self._syncing_fields:
            return
        self.kyouka_settings.apply(self.config.kyouka_sync)
        self.tl_settings.apply(self.config.github_tl)
        s = self.config.sources
        s.caravan_db_path = self.row_caravan_db.local_value()
        s.caravan_font_path = self.row_caravan_font.local_value()
        s.master_db.local_path = self.row_master_db.local_value()
        s.master_db.cdn_url = self.row_master_db.cdn_value()
        s.jp_textures.local_path = self.row_jp_dir.local_value()
        s.jp_textures.cdn_url = self.row_jp_dir.cdn_value()
        s.global_datamine_root = self.row_global_datamine.local_value()
        self.config.options.reference_mode = self.reference_mode_combo.currentData() or "auto"
        s.name_dictionary.local_path = self.row_name_dict.local_value()
        s.name_dictionary.cdn_url = self.row_name_dict.cdn_value()
        s.va_dictionary.local_path = self.row_va_dict.local_value()
        s.va_dictionary.cdn_url = self.row_va_dict.cdn_value()
        s.unit_names_fallback.local_path = self.row_unit_fb.local_value()
        s.unit_names_fallback.cdn_url = self.row_unit_fb.cdn_value()
        s.name_overrides = self.row_overrides.local_value()
        s.serif_dictionary.local_path = self.row_serif_dict.local_value()
        s.serif_dictionary.cdn_url = self.row_serif_dict.cdn_value()
        s.serif_overrides = self.row_serif_overrides.local_value()
        s.character_text_dir.local_path = self.row_char_text_dir.local_value()
        s.font_path = self.row_font.local_value()
        s.serif_font_path = self.row_serif_font.local_value()
        s.serif_qc_samples = self.row_serif_qc_samples.local_value()

        self.config.outputs.active_en_dir = self.row_en_dir.local_value()
        self.config.outputs.work_dir = self.row_work_dir.local_value() or "_work/quria_name"

        self.config.options.pad_canvas = self.chk_pad.isChecked()
        self.config.options.embed_gallery_images = self.chk_embed_html.isChecked()
        self.btn_save_cfg.setText("Save config.json *" if self.config != self._saved_config else "Save config.json")
        self._invalidate_changed_sources()
        old = self._tl_snapshot
        if (not old or old.config_path != self.config.config_path or old.sources != self.config.sources
                or old.outputs != self.config.outputs or old.github_tl != self.config.github_tl
                or old.options != self.config.options or old.kyouka_sync != self.config.kyouka_sync):
            self._invalidate_tl()

    def _on_config_edited(self) -> None:
        if self._syncing_fields or self._syncing_jp:
            return
        self._sync_config_from_fields()
        self.refresh_preflight()
        self._refresh_cli_strip()

    def refresh_preflight(self) -> None:
        if self._syncing_jp:
            return
        self._sync_config_from_fields()
        module = self.registry.get(self.active_module_id)
        report = module.preflight(self.config)
        by_key = {item.key: item for item in report.items}
        jp_spec = self.config.jp_source_for(self.config.active_module)
        jp_path = jp_spec.local_path or jp_spec.cdn_url or "(not configured)"
        self.resolved_paths_lbl.setText(
            f"{self.config.active_module.title()} resolved paths:\n"
            f"JP: {jp_path}\nEN: {self.config.active_en_path or '(not configured)'}\n"
            f"Work: {self.config.work_path}"
        )

        mapping = {
            "master_db": self.row_master_db,
            "caravan_db_path": self.row_caravan_db,
            "caravan_font_path": self.row_caravan_font,
            "jp_textures": self.row_jp_dir,
            "global_datamine_root": self.row_global_datamine,
            "name_dictionary": self.row_name_dict,
            "va_dictionary": self.row_va_dict,
            "unit_names_fallback": self.row_unit_fb,
            "name_overrides": self.row_overrides,
            "serif_dictionary": self.row_serif_dict,
            "serif_overrides": self.row_serif_overrides,
            "character_text_dir": self.row_char_text_dir,
            "font_path": self.row_font,
            "serif_font_path": self.row_serif_font,
            "serif_qc_samples": self.row_serif_qc_samples,
            "active_en_dir": self.row_en_dir,
            "work_dir": self.row_work_dir,
        }
        for key, widget in mapping.items():
            item = by_key.get(key)
            if item is not None:
                widget.set_status(item.status, item.detail)

        # Surface 0-match JP texture warning on the JP Source row tooltip/status
        jp_match = by_key.get("jp_texture_matches")
        if jp_match is not None and jp_match.status == "WARNING":
            self.row_jp_dir.set_status("WARNING", jp_match.detail)

        if self.active_module_id == "caravan":
            info = by_key.get("alphaswap") or by_key.get("inputs")
            if info:
                self.reference_status_lbl.setText(f"[{info.status}] {info.label} · {info.detail}")
                self.reference_status_lbl.setToolTip(info.detail)
            db = by_key.get("caravan_db_path")
            if db:
                self.resolved_paths_lbl.setText(self.resolved_paths_lbl.text() + f"\nJP DB: {db.detail}")
        if "global_datamine_root" in by_key:
            item = by_key["global_datamine_root"]
            mode = "Reference audit" if self.config.reference_audit_for(self.active_module_id) else "Incremental"
            if self.active_module_id == "serif":
                if item.status == "OK":
                    source = "External → Crunchyroll/ (RO) → Global/"
                elif self.config.has_crunchyroll_serif_reference:
                    source = "Crunchyroll/ (RO) → Global/ fallback"
                else:
                    source = "Repository Global/ fallback (may be edited)"
            else:
                source = "External Global originals" if item.status == "OK" else "Repository Global fallback (may be edited)"
            self.reference_status_lbl.setText(f"{mode} | {source}")
            self.reference_status_lbl.setToolTip(item.detail)
        if "global_guard" in by_key:
            self.lock_global_lbl.setText(f"🔒 {by_key['global_guard'].label} — {by_key['global_guard'].detail}")
        if "manual_guard" in by_key:
            self.lock_manual_lbl.setText(f"🔒 {by_key['manual_guard'].label} — {by_key['manual_guard'].detail}")

        self.preflight_pill.setToolTip("\n".join(report.summary_lines()))
        if report.ok:
            if "alphaswap" in by_key and by_key["alphaswap"].status == "WARNING":
                self.preflight_pill.setText("AlphaSwap warning")
                self.preflight_pill.setStyleSheet(f"color: {COLOR_GOLD}; font-weight: 600;")
            elif jp_match is not None and jp_match.status == "WARNING":
                self.preflight_pill.setText(f"Preflight: 0 {self.active_module_id.title()} PNGs")
                self.preflight_pill.setStyleSheet(
                    f"padding: 4px 10px; border-radius: 10px; background: #4A3514; color: {COLOR_GOLD}; font-weight: 600;"
                )
            else:
                self.preflight_pill.setText("Preflight: Ready")
                self.preflight_pill.setStyleSheet(
                    f"padding: 4px 10px; border-radius: 10px; background: #143627; color: {COLOR_GREEN}; font-weight: 600;"
                )
        else:
            missing_n = len(report.missing_required)
            self.preflight_pill.setText(f"Preflight: {missing_n} Input Issue(s)")
            self.preflight_pill.setStyleSheet(
                f"padding: 4px 10px; border-radius: 10px; background: #4A1920; color: {COLOR_RED}; font-weight: 600;"
            )

    def _refresh_cli_strip(self) -> None:
        self._sync_config_from_fields()
        if self.name_tabs.currentIndex() == 1:
            cmd = build_cli_command(
                self.config,
                subcommand="qc",
                embed_images=self.chk_embed_html.isChecked(),
                qc_ids=self.qc_id_filter.text().strip(),
            )
        else:
            cmd = build_cli_command(
                self.config,
                subcommand="run",
                apply_stage=self.chk_apply_stage.isChecked(),
                recolor=self.chk_recolor.isChecked(),
                render_drafts=self.active_module_id == "caravan" or self.chk_drafts.isChecked(),
                embed_images=self.chk_embed_html.isChecked(),
            )
        self.cli_strip.setText(cmd)

    def _copy_cli_to_clipboard(self) -> None:
        QApplication.clipboard().setText(self.cli_strip.text())
        self._log("Copied equivalent CLI command to clipboard.")

    def _log(self, message: str) -> None:
        self.log_console.appendPlainText(message)

    def _open_config_dialog(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(self, "Open config.json", str(Path.cwd()), "JSON (*.json)")
        if not chosen:
            return
        try:
            self.config = load_config(Path(chosen))
            self._populate_fields_from_config()
            self._switch_mode(self.config.active_module)
            self._log(f"Loaded config: {chosen}")
        except Exception as err:
            QMessageBox.critical(self, "Config Load Error", str(err))

    def _save_config_dialog(self) -> None:
        self._sync_config_from_fields()
        default_dest = str(self.config.config_path or (Path.cwd() / "config.json"))
        chosen, _ = QFileDialog.getSaveFileName(self, "Save config.json", default_dest, "JSON (*.json)")
        if not chosen:
            return
        self._save_config_to(Path(chosen))

    def _save_config_to(self, path: Path, *, automatic: bool = False) -> None:
        try:
            candidate = deepcopy(self.config)
            candidate.normalize_shared_roots()
            if automatic:
                dest = path.resolve()
                repo = candidate.resolve_path(candidate.outputs.active_en_dir)
                protected = {"manual", "global", "priconnere-tl"}
                if (repo and dest.is_relative_to(repo)) or any(p.name.casefold() in protected for p in dest.parents):
                    raise PermissionError("Use Save config.json to choose a location outside the translation tree.")
            saved = save_config(candidate, path)
        except (OSError, ValueError, RuntimeError) as exc:
            QMessageBox.warning(self, "Config not saved", f"Current settings remain in memory.\n{exc}")
            return
        self.config = candidate
        self._populate_fields_from_config()
        self.refresh_preflight()
        self._refresh_cli_strip()
        self._log(f"Saved config: {saved}")

    def _init_config_dialog(self) -> None:
        chosen, _ = QFileDialog.getSaveFileName(
            self, "Initialize Starter config.json", str(Path.cwd() / "config.json"), "JSON (*.json)"
        )
        if not chosen:
            return
        try:
            cfg_p, ovr_p = init_default_config(Path(chosen), force=True)
            self.config = load_config(cfg_p)
            self._populate_fields_from_config()
            self._switch_mode(self.config.active_module)
            self._log(f"Initialized starter config ({cfg_p}) and overrides ({ovr_p}).")
        except Exception as err:
            QMessageBox.critical(self, "Init Config Error", str(err))

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._startup_pending:
            self._startup_pending = False
            if self.active_module_id == "caravan":
                return
            QTimer.singleShot(0, self._check_jp)
            if self.config.github_tl.enabled:
                QTimer.singleShot(0, self._check_tl)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._closing = True
        if self._tl_worker:
            self._tl_worker.requestInterruption()
        if self._worker or self._jp_check_worker or self._tl_worker:
            # Never destroy a running QThread or interrupt a DB replacement.
            event.ignore()
            self.centralWidget().setEnabled(False)
            self.jp_bar.status.setText("Closing when background work finishes…")
            return
        super().closeEvent(event)

    @property
    def _syncing_jp(self) -> bool:
        return self._worker is not None and self._worker.task_name == "jp_sync"

    def _invalidate_changed_sources(self) -> None:
        old = self._jp_snapshot
        cfg = self.config
        if (
            old and old.config_path == cfg.config_path and old.sources == cfg.sources
            and old.outputs == cfg.outputs and old.kyouka_sync == cfg.kyouka_sync
            and old.options == cfg.options
        ):
            return
        # Replace the snapshot even if a subsequent edit restores the original text.
        self._jp_snapshot = deepcopy(cfg)
        self.jp_bar.refresh_discovery(cfg)
        if old and old.config_path == cfg.config_path and old.sources.jp_textures == cfg.sources.jp_textures:
            self.jp_bar.reset("JP sources unchecked • Settings changed", keep_issue=True)
        else:
            self.jp_bar.reset("JP sources unchecked")

    def _use_detected_kyouka(self) -> None:
        if self._closing or self._worker or self._jp_check_worker:
            return
        root = self.jp_bar.detected_root(self.config)
        if root is None:
            self.jp_bar.refresh_discovery(self.config)
            return
        self.kyouka_settings.root.local_edit.setText(str(root))
        self.jp_bar.show_message("Kyouka folder selected. Choose Check JP sources to verify it.")

    def _switch_to_kyouka_db(self) -> None:
        if self._closing or self._worker or self._jp_check_worker:
            return
        self._sync_config_from_fields()
        report = self.jp_bar.report
        if not report or not report.kyouka_db_path:
            return
        target = Path(report.kyouka_db_path)
        if not target.is_absolute() or not target.is_file():
            QMessageBox.warning(self, "Master DB unavailable", f"Check the Kyouka installation. Cannot find:\n{target}")
            return
        # Normal editing refreshes preflight and invalidates the old JP check.
        self.row_master_db.local_edit.setText(str(target))
        self._invalidate_reviews()
        if self.config.config_path:
            self._save_config_to(self.config.config_path, automatic=True)
        self._check_jp()

    def _check_jp(self) -> None:
        if self._closing or self._syncing_jp or self._jp_check_worker:
            return
        self._sync_config_from_fields()
        cfg = self._jp_snapshot
        if not cfg or not cfg.kyouka_sync.root:
            self.jp_bar.show_message("Set the Kyouka installation folder in Sources to check JP versions.")
            return
        self._checking_config = cfg
        checker = self._jp_checker
        self.jp_bar.reset("Checking JP Master DB and Name / Serif coverage…", keep_issue=True)
        self.jp_bar.setEnabled(False)
        worker = TaskWorker("jp_check", lambda: checker.check(cfg), parent=self)
        self._jp_check_worker = worker
        worker.finished.connect(self._jp_checked)
        worker.start()

    @Slot()
    def _jp_checked(self) -> None:
        worker = self._jp_check_worker
        assert worker is not None
        snapshot = self._checking_config
        self._checking_config = None
        self._jp_check_worker = None
        worker.deleteLater()
        if self._closing:
            self.close()
            return
        self.jp_bar.setEnabled(True)
        self._invalidate_changed_sources()
        if snapshot is not self._jp_snapshot:
            return
        report = worker.result or JPCheck(warnings=[str(worker.error or "Check interrupted")])
        self.jp_bar.present(report)
        self._log(self.jp_bar.status.text())

    def _update_jp(self) -> None:
        if self._closing or self._worker or self._jp_check_worker:
            return
        self._sync_config_from_fields()
        if not self.jp_bar.actionable:
            return
        if not self.config.kyouka_sync.root:
            self.jp_bar.show_message("Set the Kyouka installation folder in Sources before updating.")
            return
        cfg = deepcopy(self.config)
        repair = self.jp_bar.repair
        self._start_worker("jp_sync", lambda: sync_jp(cfg, repair_paths=[repair] if repair else None))

    def _start_worker(self, task_name: str, fn) -> None:
        if self._closing or self._worker is not None:
            return
        worker = TaskWorker(task_name, fn, parent=self)
        self._worker = worker
        worker.finished.connect(self._worker_finished)
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setFormat(f"Running: {task_name}...")
        self._set_action_buttons_enabled(False)
        if self.active_module_id == "caravan" or task_name == "serif_ocr" or task_name.startswith("tl_"):
            self.centralWidget().setEnabled(False)
        if self._syncing_jp:
            self.jp_bar.show_message("Updating JP sources…")
            self.centralWidget().setEnabled(False)
        worker.start()

    @Slot()
    def _worker_finished(self) -> None:
        worker = self._worker
        assert worker is not None
        self._worker = None
        worker.deleteLater()
        if self._closing:
            self.close()
            return
        if self.active_module_id == "caravan" or worker.task_name in {"jp_sync", "serif_ocr"} or worker.task_name.startswith("tl_"):
            self.centralWidget().setEnabled(True)
        if worker.task_name == "jp_sync":
            self._set_action_buttons_enabled(True)
            self._finish_jp_sync(worker.result, worker.error)
        elif worker.error:
            if isinstance(worker.error, InvalidPNGHeader):
                self.jp_bar.inspect_failure(self.config, worker.error.path)
            self._on_worker_error(worker.task_name, str(worker.error))
        else:
            self._on_worker_success(worker.task_name, worker.result)

    def _finish_jp_sync(self, result: JPSync | None, error: Exception | None) -> None:
        # Failure or cancellation can follow a successful DB replacement or partial extraction.
        if result is None:
            result = JPSync(warnings=[str(error or "Sync interrupted. Check JP sources again.")])
        summary = sync_summary(result)
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(int(result.status == "ok"))
        self.progress_bar.setFormat(summary)
        self._log(summary)
        for warning in result.warnings:
            self._log(warning)
        for bundle, reason in result.failed.items():
            self._log(f"{bundle}: {reason}")
        repair = self.jp_bar.repair
        self.jp_bar.reset(summary)
        self.jp_bar.present(result)
        if repair and result.status != "ok" and f"unit_{repair.stem}.unity3d" not in result.repaired:
            self.jp_bar.inspect_failure(self.config, repair)
        self._invalidate_reviews()
        try:
            self.refresh_preflight()
        except Exception as exc:
            self.preflight_pill.setText("Preflight failed")
            self.preflight_pill.setToolTip(str(exc))
            self._log(f"Preflight failed after JP sync: {exc}")

    def _invalidate_reviews(self, *, serif_only: bool = False) -> None:
        self.decisions = []
        self._update_badges_and_table()
        self.jp_preview_title.setText("JP Datamine")
        self.en_preview_title.setText("EN Staged / Reference")
        self.preview_meta_lbl.setText("Previous results are stale. Choose Run Pipeline to refresh.")
        modules = ("serif",) if serif_only else tuple(self._qc_cache)
        self._stale_galleries.update(modules)
        self._on_row_selected()
        self.name_gallery_path = None
        self.btn_open_name_html.setEnabled(False)
        for module in modules:
            self._qc_cache[module].update(rows=[], gallery=None, sheets_dir=None)
        self.qc_rows = []
        self.qc_gallery_path = self.qc_sheets_dir = None
        self.btn_qc_open_html.setEnabled(False)
        self.btn_qc_open_sheets.setEnabled(False)
        self._fill_qc_table()
        self.qc_reference_label.setText("Official EN")
        self.qc_candidate_label.setText("Candidate")
        self._on_qc_row_selected()
        reason = "Serif translations changed." if serif_only else "JP sources may have changed."
        self.qc_status_lbl.setText(f"{reason} Generate QC again to refresh.")
        self._log("Previous reviews are stale. Use Run Pipeline or Generate QC when ready.")

    def _set_action_buttons_enabled(self, enabled: bool) -> None:
        self.tl_bar.setEnabled(enabled)
        self.btn_tl_check.setEnabled(enabled and self._tl_worker is None)
        for btn in (
            self.jp_bar.switch_db,
            self.jp_bar.use_detected,
            self.jp_bar.update_sources,
            self.btn_preflight,
            self.btn_run,
            self.btn_serif_ocr,
            self.btn_validate,
            self.btn_promote_all,
            self.btn_export_html,
            self.btn_export_light_html,
            self.btn_qc_generate,
            self.btn_run_quality_control,
            self.btn_mode_name,
            self.btn_mode_serif,
            self.btn_mode_caravan,
        ):
            btn.setEnabled(enabled)

    def _invalidate_tl(self) -> None:
        if self._tl_worker:
            self._tl_worker.requestInterruption()
        self._tl_snapshot = deepcopy(self.config)
        self._tl_checked = None
        self.btn_tl_import.hide()
        self.tl_status.setText("TL unchecked")
        self.tl_status.setToolTip("")

    def _check_tl(self) -> None:
        if self._closing or self._tl_worker:
            return
        self._sync_config_from_fields()
        self._invalidate_tl()
        cfg = self._tl_snapshot
        self._tl_checking = cfg
        self.tl_status.setText("Checking GitHub…")
        self.btn_tl_check.setEnabled(False)

        def check() -> TranslationCheck:
            return check_github_serif_tl(cfg, cancelled=QThread.currentThread().isInterruptionRequested)

        worker = TaskWorker("tl_check", check, parent=self)
        self._tl_worker = worker
        worker.finished.connect(self._finish_tl_check)
        worker.start()

    @Slot()
    def _finish_tl_check(self) -> None:
        worker = self._tl_worker
        assert worker is not None
        self._tl_worker = None
        worker.deleteLater()
        if self._closing:
            self.close()
            return
        self.btn_tl_check.setEnabled(self._worker is None)
        if self._tl_checking is not self._tl_snapshot:
            return
        if worker.error:
            self.tl_status.setText("Check failed")
            self._log(f"GitHub TL check failed: {worker.error}")
            return
        self._tl_checked = worker.result
        result = self._tl_checked.result
        self._log_tl_result(result)
        self.tl_status.setText(f"{result.actionable} new • {len(result.rejected_rows)} rejected")
        self.tl_status.setToolTip(result.summary())
        self.btn_tl_import.setText(f"Import {result.actionable} Translation{'s' if result.actionable != 1 else ''}")
        self.btn_tl_import.setVisible(result.actionable > 0)

    def _log_tl_result(self, result: ImportResult) -> None:
        self._log(f"Serif TL • {result.summary()}")
        for issue in result.rejected_rows:
            self._log(f"Rejected {issue}")

    def _request_tl(self, *, offer_ocr: bool = True) -> None:
        if self._closing or self._worker or self.active_module_id != "serif":
            return
        self._sync_config_from_fields()
        cfg = deepcopy(self.config)
        rows = list(self.decisions) or None
        if offer_ocr and rows and any(
            d.bucket == BUCKET_UNMAPPED_TEXT and not d.source_text_jp for d in rows
        ):
            choice = QMessageBox.question(
                self, "Missing JP text", "Run Local OCR before export? Choose No to export only transcribed rows.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
            )
            if choice == QMessageBox.StandardButton.Cancel:
                return
            if choice == QMessageBox.StandardButton.Yes:
                self._start_worker("tl_ocr", lambda: run_serif_ocr(cfg, decisions=rows))
                return
        target = cfg.github_tl
        choice = QMessageBox.question(
            self, "Request Translation (GitHub MCP)",
            f"Upload the JP input CSV to {target.repo} on {target.branch} using local GitHub credentials?\n"
            "Choose No to include the CSV directly in the prompt. Missing credentials also use inline CSV.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.No,
        )
        if choice != QMessageBox.StandardButton.Cancel:
            push = choice == QMessageBox.StandardButton.Yes
            self._start_worker("tl_export", lambda: export_serif_tl_batch(cfg, decisions=rows, push=push))

    def _import_tl(self) -> None:
        self._sync_config_from_fields()
        checked = self._tl_checked
        if checked and checked.result.actionable and self.active_module_id == "serif":
            cfg = deepcopy(self.config)
            self._start_worker("tl_import", lambda: sync_github_serif_tl(cfg, apply=True, checked=checked))

    def _pick_tl_csv(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(self, "Import translated Serif CSV", "", "CSV (*.csv)")
        if chosen:
            self._preview_tl_csv(Path(chosen))

    def _preview_tl_csv(self, path: Path) -> None:
        self._sync_config_from_fields()
        cfg = deepcopy(self.config)

        def preview():
            data = path.read_bytes()
            return path, data, import_local_serif_csv(cfg, path, expected=data)

        self._start_worker("tl_preview", preview)

    def _confirm_tl_csv(self, path: Path, data: bytes, result: ImportResult) -> None:
        self._log_tl_result(result)
        summary = f"{path.name}\n{result.summary()}"
        if not result.actionable:
            QMessageBox.information(self, "Serif CSV", summary + "\nNothing to import. See the log for details.")
            return
        cfg = deepcopy(self.config)
        answer = QMessageBox.question(self, "Import Serif CSV", summary + "\nImport new translations only?")
        if answer == QMessageBox.StandardButton.Yes:
            self._start_worker("tl_import", lambda: import_local_serif_csv(cfg, path, apply=True, expected=data))

    def _finish_tl_import(self, result: ImportResult) -> None:
        self._invalidate_tl()
        self._log_tl_result(result)
        self.tl_status.setText(f"{result.imported} imported")
        if result.imported:
            self._invalidate_reviews(serif_only=True)
            self._log("Serif translations ready. Choose Run Pipeline to render new drafts.")

    def _run_serif_ocr(self) -> None:
        if self._worker or self.active_module_id != "serif":
            return
        if not self.decisions:
            QMessageBox.information(self, "Local OCR", "Choose Run Pipeline first to identify missing Serif text.")
            return
        self._sync_config_from_fields()
        config = deepcopy(self.config)
        rows = list(self.decisions)
        self._log("Checking unmapped Serif banners for missing JP text…")
        self._start_worker("serif_ocr", lambda: run_serif_ocr(config, decisions=rows))

    def _finish_serif_ocr(self, result: OcrResult) -> None:
        self._log(result.summary())
        for label, issues in (("Suspect", result.suspects), ("Failed", result.failures)):
            for filename, reason in issues.items():
                self._log(f"{label} {filename}: {reason}")
        for dec in self.decisions:
            update = result.updates.get(dec.filename)
            if not update:
                continue
            dec.source_text_jp = update["jp_text"]
            dec.target_text_en = update["en_text"]
            if dec.target_text_en:
                dec.mapping_status = "MAPPED"
                dec.bucket = BUCKET_MISSING_MASTER
                dec.text_source = "serif_dictionary"
                dec.proposal = "Run Pipeline to render the matched translation."
            dec.reason = result.suspects.get(dec.filename) or dec.proposal
        self._update_badges_and_table()
        if result.transcribed:
            self._invalidate_tl()
            self._log("Dictionary updated. Run Pipeline to refresh reports and drafts.")
        if result.failures:
            self.progress_bar.setFormat("Local OCR completed with failures")
            QMessageBox.warning(self, "Local OCR", result.summary() + "\nSee the log for failed items.")

    def _run_pipeline_async(self) -> None:
        if self._syncing_jp:
            return
        self._sync_config_from_fields()
        mod_id = self.active_module_id
        module = self.registry.get(mod_id)
        report = module.preflight(self.config)
        if not report.ok:
            QMessageBox.warning(
                self,
                "Preflight Missing Required Paths",
                "Fix missing required sources/folders before running:\n\n" + "\n".join(report.summary_lines()),
            )
            return

        apply_stage = self.chk_apply_stage.isChecked()
        recolor = self.chk_recolor.isChecked()
        render_drafts = mod_id == "caravan" or self.chk_drafts.isChecked()
        embed = self.chk_embed_html.isChecked()
        cfg = self.config

        self._log(f"Starting {module.display_name} pipeline...")
        self._start_worker(
            "run",
            lambda: module.run(
                cfg,
                apply_stage=apply_stage,
                recolor=recolor,
                render_drafts=render_drafts,
                embed_images=embed,
            ),
        )

    def _run_validate_async(self) -> None:
        self._sync_config_from_fields()
        module = self.registry.get(self.active_module_id)
        cfg = self.config
        self._log(f"Running fail-fast QA validation ({module.module_id})...")
        self._start_worker("validate", lambda: module.validate(cfg, check_git_clean=True))

    def _promote_caravan(self, selected: list[TriageDecision]) -> None:
        if not selected:
            QMessageBox.information(self, "Caravan", "No visible drafts to promote.")
            return
        self._sync_config_from_fields()
        module = self.registry.get("caravan")
        assert isinstance(module, CaravanTextureModule)
        cfg = deepcopy(self.config)
        lines = "\n".join(f"{d.texture_id:06d} · {d.target_text_en}" for d in selected)
        prompt = QMessageBox(self)
        prompt.setWindowTitle("Approve Caravan drafts")
        prompt.setText(f"Promote {len(selected)} reviewed draft(s) to {cfg.active_en_path}?")
        prompt.setInformativeText(lines if len(selected) <= 20 else "Expand Details for all selected IDs.")
        if len(selected) > 20:
            prompt.setDetailedText(lines)
        prompt.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
        prompt.setDefaultButton(QMessageBox.StandardButton.Cancel)
        if prompt.exec() == QMessageBox.StandardButton.Yes:
            self._start_worker("promote", lambda: module.approve_reviewed(cfg, selected))

    def _run_promote_all_async(self) -> None:
        if self.active_module_id == "caravan":
            self._promote_caravan([d for d in self._filtered_decisions if d.draft_rendered])
            return
        self._sync_config_from_fields()
        is_serif = self.active_module_id == "serif"
        body = (
            "Promote reviewed Serif files?\n\n"
            "• Staged_Exact_Match/ → Global/ (add only)\n"
            "• Unwrapped_Review/ and Squeezed_Review/ → Re_Fit/<Character>/\n"
            "• Draft_Rendered/ → Re_Image/<Character>/\n"
            "• Existing files, Crunchyroll/ and Manual/ remain untouched."
            if is_serif
            else "Promote staged assets into active provenance folders?\n\n"
            "• Staged_Exact_Match/  → Global/ (STRICT ADD-ONLY)\n"
            "• Needs_Review_Recolored/ → Re_Color/\n"
            "• Draft_Rendered/ → Re_Image/\n"
            "• Manual/ remains strictly read-only."
        )
        reply = QMessageBox.question(self, "Confirm Promotion", body)
        if reply != QMessageBox.StandardButton.Yes:
            return
        module = self.registry.get(self.active_module_id)
        cfg = self.config
        self._log(f"Promoting approved {module.module_id} assets...")
        self._start_worker(
            "promote",
            lambda: module.promote(cfg, apply_changes=True, fan_out=(not is_serif)),
        )

    def _run_export_html_async(self, embed: bool) -> None:
        if self._syncing_jp:
            return
        self._sync_config_from_fields()
        module = self.registry.get(self.active_module_id)
        cfg = self.config
        report = module.preflight(cfg)
        if not report.ok:
            QMessageBox.warning(self, f"Invalid {module.display_name} inputs", "\n".join(report.summary_lines()))
            return
        label = "Self-Contained Base64 HTML" if embed else "Lightweight Relative HTML"
        self._log(f"Exporting {label} ({module.module_id})...")
        self._start_worker("preview", lambda: module.build_previews(cfg, embed_images=embed))

    def _on_worker_success(self, task_name: str, result: object) -> None:
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(1)
        self.progress_bar.setFormat(f"Completed: {task_name}")
        self._set_action_buttons_enabled(True)

        if task_name in {"serif_ocr", "tl_ocr"} and isinstance(result, OcrResult):
            self._finish_serif_ocr(result)
            if task_name == "tl_ocr":
                self._request_tl(offer_ocr=False)
        elif task_name == "tl_export" and isinstance(result, TranslationRequest):
            self._log(result.summary())
            if result.prompt:
                show_request(self, result)
            else:
                QMessageBox.information(self, "Request Translation", result.summary())
        elif task_name == "tl_preview":
            self._confirm_tl_csv(*result)
        elif task_name == "tl_import" and isinstance(result, ImportResult):
            self._finish_tl_import(result)
        elif task_name in {"name_qc", "serif_qc"} and isinstance(result, dict):
            mod_key = "serif" if task_name == "serif_qc" else "name"
            self.qc_rows = result["rows"]
            self.qc_gallery_path = Path(result["gallery"])
            self.qc_sheets_dir = Path(result["sheets_dir"]) if result.get("sheets_dir") else None
            self._qc_cache[mod_key] = {
                "rows": list(self.qc_rows),
                "gallery": self.qc_gallery_path,
                "sheets_dir": self.qc_sheets_dir,
            }
            self.btn_qc_open_html.setEnabled(self.qc_gallery_path.is_file())
            self.btn_qc_open_sheets.setEnabled(bool(self.qc_sheets_dir and self.qc_sheets_dir.is_dir()))
            self._fill_qc_table()
            label = "Serif QC" if mod_key == "serif" else "Name QC"
            self._log(
                f"{label} generated: {result['rendered']}/{result['total']} candidate(s), "
                f"HTML: {result['gallery']}"
            )
            extra = (
                f" Missing-glyph items: {result.get('missing_glyph_items', 0)}. "
                f"Contact sheets: {len(result.get('sheets') or [])}."
                if mod_key == "serif"
                else ""
            )
            self._show_report_dialog(
                f"{label} ready", self.qc_gallery_path,
                f"Rendered {result['rendered']} of {result['total']} QC items. "
                f"Archived run: {result['run_id']}.{extra} Original files unchanged.",
            )
        elif task_name == "run" and isinstance(result, RunResult):
            self._stale_galleries.discard(result.module_id)
            self.decisions = result.decisions
            if result.module_id == "caravan":
                stats = Counter(d.mapping_status for d in self.decisions)
                self._log(f"Caravan · {len(self.decisions)} JP names · {dict(stats)}")
                self._log(f"Coverage: {result.reports['coverage_report']}")
                for decision in self.decisions:
                    if decision.mapping_status in {"CONFLICT", "UNMAPPED_JP_NAME", "SKIPPED"}:
                        self._log(f"{decision.filename} · {decision.reason}")
                self.search_input.clear()
                self._set_bucket_filter("DRAFT_RENDERED" if stats["DRAFT"] else "ALL")
            self.preview_meta_lbl.setText("Select a texture row to inspect JP and English previews.")
            self.name_gallery_path = Path(result.reports["gallery"])
            self.btn_open_name_html.setEnabled(self.name_gallery_path.is_file())
            self._update_badges_and_table()
            invalid = next((d for d in self.decisions if d.mapping_status == "INVALID_PNG"), None)
            if invalid and invalid.jp_path:
                self.jp_bar.inspect_failure(self.config, invalid.jp_path)
            is_serif = result.module_id == "serif"
            self._log(
                f"Run complete ({result.module_id}, {result.schema_kind}) — {len(result.decisions)} textures scanned, "
                f"{result.unmapped_count} unmapped. Gallery: {result.reports['gallery']}"
            )
            if len(result.decisions) == 0 and result.calibration_summary:
                self._log(f"[WARN] {result.calibration_summary}")
            if result.module_id == "caravan":
                if self.table.rowCount():
                    self.table.setCurrentCell(0, 0)
                self._on_row_selected()
                return
            if result.unmapped_count > 0:
                if is_serif:
                    QMessageBox.information(
                        self,
                        "Unmapped Serif Lines Detected",
                        f"{result.unmapped_count} Serif banner(s) have no EN translation mapped and were "
                        "safely skipped from rendering.\n\nChoose Run Local OCR for missing JP, filter by 'Unmapped Text' and click "
                        "'Add / Edit EN Serif Text…', or fill reports/unmapped_serifs.csv.",
                    )
                else:
                    QMessageBox.warning(
                        self,
                        "Unmapped JP Character Names Detected",
                        f"{result.unmapped_count} unit(s) in master.db could not be mapped to English and were "
                        "safely skipped from draft rendering.\n\nFilter by 'Unmapped JP' and click "
                        "'Add JP → EN Override…' to map them.",
                    )
        elif task_name == "validate" and isinstance(result, ValidationSummary):
            if self.active_module_id == "caravan":
                self._log(f"Caravan validation passed · {result.bucket_counts}")
                return
            self._log(
                f"QA PASSED — unique={result.unique_active_filenames}, va_parity={result.va_parity_checked}, "
                f"exact={result.staged_exact_count}, recolor={result.staged_recolor_count}, "
                f"drafts={result.draft_rendered_count}, unmapped={result.unmapped_jp_count}"
            )
            QMessageBox.information(self, "QA Validation Passed", "All Quria safety and QA checks passed!")
        elif task_name == "promote" and isinstance(result, PromoteResult):
            if self.active_module_id == "caravan":
                installed = {target.name: target for _, target in result.promoted_caravan}
                skipped = {path.name: reason for path, reason in result.skipped}
                for d in self.decisions:
                    if d.filename in installed:
                        d.active_en_path = installed[d.filename]
                        d.mapping_status, d.bucket = "INSTALLED", BUCKET_EXISTING
                        d.reason = f"Promoted to {d.active_en_path}"
                    elif d.filename in skipped:
                        d.mapping_status, d.bucket = "SKIPPED", BUCKET_SPECIAL_STYLE
                        d.reason = skipped[d.filename]
                    else:
                        continue
                    d.draft_rendered = False
                    self._log(f"{d.filename} · {d.reason}")
                self._log(f"Caravan · promoted {len(installed)} · skipped {len(skipped)}")
                self._update_badges_and_table()
                self.refresh_preflight()
                return
            self._log(
                f"Promote complete — Global(add-only)={len(result.promoted_global)}, "
                f"Re_Color={len(result.promoted_recolor)}, Re_Fit={len(result.promoted_refit)}, "
                f"Re_Image={len(result.promoted_reimage)}, "
                f"fan_out={len(result.fanned_out)}, skipped={len(result.skipped)}"
            )
            self.refresh_preflight()
        elif task_name == "preview" and isinstance(result, dict):
            self._stale_galleries.discard(self.active_module_id)
            self.name_gallery_path = Path(result["gallery"])
            self.btn_open_name_html.setEnabled(self.name_gallery_path.is_file())
            self._log(f"Exported gallery HTML: {self.name_gallery_path}")
            self._show_report_dialog("Gallery Exported", self.name_gallery_path,
                                     "Pipeline review gallery is ready.")

    def _on_worker_error(self, task_name: str, error_msg: str) -> None:
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat(f"Failed: {task_name}")
        self._set_action_buttons_enabled(True)
        self._log(f"[ERROR] {task_name}: {error_msg}")
        QMessageBox.critical(self, f"{task_name.title()} Failed", error_msg)

    def _update_badges_and_table(self) -> None:
        counts = Counter(d.bucket for d in self.decisions)
        draft_n = sum(1 for d in self.decisions if d.draft_rendered)
        unmapped_n = sum(
            1
            for d in self.decisions
            if d.mapping_status in {"UNMAPPED_JP_NAME", "UNMAPPED_TEXT"} or d.bucket == BUCKET_UNMAPPED_TEXT
        )

        for key, predicate in self._serif_filters.items():
            self.badge_buttons[key].set_count(sum(predicate(d) for d in self.decisions))
        self.badge_buttons["ALL"].set_count(len(self.decisions))
        self.badge_buttons[BUCKET_EXACT_MATCH].set_count(counts[BUCKET_EXACT_MATCH])
        self.badge_buttons[BUCKET_NEEDS_RECOLOR].set_count(counts[BUCKET_NEEDS_RECOLOR])
        self.badge_buttons["DRAFT_RENDERED"].set_count(draft_n)
        self.badge_buttons[BUCKET_MISSING_MASTER].set_count(counts[BUCKET_MISSING_MASTER])
        self.badge_buttons["UNMAPPED_JP"].set_count(unmapped_n)
        self.badge_buttons[BUCKET_SPECIAL_STYLE].set_count(counts[BUCKET_SPECIAL_STYLE])
        existing_n = sum(1 for d in self.decisions if d.bucket == BUCKET_EXISTING or d.active_en_path is not None)
        self.badge_buttons[BUCKET_EXISTING].set_count(existing_n)
        self._apply_table_filter()

    def _set_bucket_filter(self, key: str) -> None:
        self._active_filter = key
        for k, btn in self.badge_buttons.items():
            btn.set_active(k == key)
        self._apply_table_filter()

    _serif_filters = {
        "PADDED": lambda d: d.padded,
        "DIMENSION_MISMATCH": lambda d: d.mapping_status == "DIMENSION_MISMATCH",
        "TWO_LINE": lambda d: d.suspected_two_line,
        "SQUEEZE": lambda d: d.scale_x < 1,
        "OVER_LIMIT_PROPOSAL": lambda d: bool(getattr(d, "limit_exceeded", False)),
    }

    def _apply_table_filter(self) -> None:
        query = self.search_input.text().strip().lower()
        is_serif = self.active_module_id == "serif"
        filtered: list[TriageDecision] = []
        for dec in self.decisions:
            if self._active_filter in self._serif_filters:
                if not self._serif_filters[self._active_filter](dec):
                    continue
            elif self._active_filter == "DRAFT_RENDERED":
                if not dec.draft_rendered:
                    continue
            elif self._active_filter == "UNMAPPED_JP":
                if not (dec.mapping_status in {"UNMAPPED_JP_NAME", "UNMAPPED_TEXT"} or dec.bucket == BUCKET_UNMAPPED_TEXT):
                    continue
            elif self._active_filter == BUCKET_EXISTING:
                if not (dec.bucket == BUCKET_EXISTING or dec.active_en_path is not None):
                    continue
            elif self._active_filter != "ALL" and dec.bucket != self._active_filter:
                continue

            if query:
                haystack = (
                    f"{dec.texture_id} {dec.unit_id or ''} {dec.variant} {dec.variant_label} "
                    f"{dec.unit_name} {dec.unit_name_jp} {dec.folder_name} {dec.voice_en} "
                    f"{dec.source_text_jp} {dec.target_text_en} {dec.bucket} {dec.problem} {dec.dimension_action} "
                    f"{dec.mapping_status}"
                ).lower()
                if query not in haystack:
                    continue
            filtered.append(dec)

        self._filtered_decisions = filtered
        self.table.setRowCount(len(filtered))
        for row_idx, dec in enumerate(filtered):
            if self.active_module_id == "caravan":
                vals = [
                    f"{dec.texture_id:06d}", dec.mapping_status, dec.target_text_en, dec.unit_name_jp,
                    dec.name_source, dec.jp_dimensions, dec.reason,
                    str(dec.source_en_path or ""), str(dec.active_en_path or ""),
                ]
            elif is_serif:
                uid_disp = str(dec.unit_id if dec.unit_id is not None else dec.texture_id)
                var_disp = f"{dec.variant} ({dec.variant_label})" if dec.variant_label else dec.variant
                char_disp = dec.unit_name or dec.unit_name_jp or "(Unknown)"
                vals = [
                    uid_disp, var_disp, dec.bucket, char_disp, dec.jp_dimensions, dec.en_dimensions,
                    dec.problem or dec.dimension_action, "Two-line?" if dec.suspected_two_line else "",
                    ("! " if dec.scale_x < .70 or getattr(dec, "height_ratio", 1.0) < 1.0 else "") + f"{dec.scale_x * 100:.1f}%",
                    dec.target_text_en, dec.source_text_jp, dec.folder_name, dec.en_source_label, str(dec.active_en_path or "Not installed"),
                    f"{dec.ink_bbox} / {dec.visible_ink_bbox}", dec.proposal, str(dec.source_en_path or ""),
                    f"{getattr(dec, 'resize_scale', 1.0) * 100:.1f}%",
                    f"{getattr(dec, 'height_ratio', 1.0) * 100:.1f}%",
                    "OVER_LIMIT_PROPOSAL" if getattr(dec, "limit_exceeded", False) else "",
                ]
            else:
                en_disp = dec.unit_name or (f"(UNMAPPED: {dec.unit_name_jp})" if dec.unit_name_jp else "(Unmapped)")
                vals = [
                    str(dec.texture_id),
                    "NONE" if dec.bucket == BUCKET_SPECIAL_STYLE else dec.bucket,
                    en_disp,
                    dec.unit_name_jp,
                    dec.target_style,
                    dec.jp_dimensions,
                    dec.voice_en,
                    dec.folder_name,
                    "Present" if dec.active_en_path else "Missing",
                ]
            for col_idx, val in enumerate(vals):
                item = QTableWidgetItem(val)
                if self.active_module_id == "caravan":
                    item.setToolTip(f"{val}\n{dec.reason}")
                elif is_serif:
                    item.setToolTip(
                        f"{val}\nEN Source / Reference — {dec.en_source_label}"
                        f"\nActive in Patch — {dec.active_en_path or 'Not installed'}"
                        f"\nProblem / Diagnosis — {dec.problem}"
                        f"\nSquash — {dec.scale_x * 100:.1f}%"
                        f"\nResize — {getattr(dec, 'resize_scale', 1.0) * 100:.1f}%"
                        f"\nHeight ratio — {getattr(dec, 'height_ratio', 1.0) * 100:.1f}%"
                        f"\nLimit exceeded — {getattr(dec, 'limit_exceeded', False)}"
                        f"\nRaw ink — {dec.ink_bbox}\nVisible ink — {dec.visible_ink_bbox}"
                        f"\nProposal / Next Step — {dec.proposal}\n{dec.reason}"
                    )
                    if getattr(dec, "limit_exceeded", False) and col_idx == 19:
                        item.setBackground(QColor("#991b1b"))
                        item.setForeground(QColor("#ffffff"))
                elif col_idx == 8 and dec.active_en_path:
                    item.setToolTip(str(dec.active_en_path))
                self.table.setItem(row_idx, col_idx, item)
        self._on_row_selected()

    def _pipeline_menu(self, pos: QPoint) -> None:
        row = self.table.rowAt(pos.y())
        if not 0 <= row < len(self._filtered_decisions):
            return
        dec = self._filtered_decisions[row]
        paths = [
            ("JP Source", dec.jp_path),
            ("Staged / Product", dec.output_path),
            ("Active EN", dec.active_en_path),
            ("Global Reference", dec.reference_path),
        ]
        if dec.source_en_path and all(dec.source_en_path != path for _, path in paths):
            paths.append(("EN Source", dec.source_en_path))
        menu = file_menu(self.table, paths)
        show_file_menu(menu, self.table.viewport().mapToGlobal(pos))

    def _dropped_png(self, event: QDropEvent) -> Path | None:
        if self._closing or self._syncing_jp:
            return None
        path = local_drop_path(event)
        if path and path.name.casefold().startswith(("chara_name_", "chara_serif_", "caravan_buddy_name_")):
            if path.suffix.casefold() == ".png" and path.is_file():
                return path
        return None

    def _dropped_tl_csv(self, event: QDropEvent) -> Path | None:
        if self._closing or self._worker or self.active_module_id != "serif":
            return None
        path = local_drop_path(event)
        return path if path and path.suffix.casefold() == ".csv" and path.is_file() else None

    def dragEnterEvent(self, event) -> None:
        if self._dropped_png(event) or self._dropped_tl_csv(event):
            accept_path_drop(event)
        else:
            event.ignore()

    def dropEvent(self, event) -> None:
        csv_path = self._dropped_tl_csv(event)
        if csv_path:
            accept_path_drop(event)
            self._preview_tl_csv(csv_path)
            return
        path = self._dropped_png(event)
        if path is None:
            event.ignore()
            return
        accept_path_drop(event)
        self._locate_png(path.name)

    def _locate_png(self, filename: str) -> None:
        key = filename.casefold()
        match = next((dec for dec in self.decisions if dec.filename.casefold() == key), None)
        if match is None:
            mode = "Serif" if key.startswith("chara_serif_") else "Name"
            if key.startswith("caravan_buddy_name_"):
                mode = "Caravan"
            reason = f"{filename} is absent from the current results." if self.decisions else "No results loaded."
            message = f"{reason} Choose {mode} and Run Pipeline to locate this file."
            self._log(message)
            self.statusBar().showMessage(message, 7000)
            return
        if match not in self._filtered_decisions:
            with QSignalBlocker(self.search_input):
                self.search_input.clear()
            self._set_bucket_filter("ALL")
        row = self._filtered_decisions.index(match)
        self.name_tabs.setCurrentIndex(0)
        self.table.setCurrentCell(row, 0)
        self.table.scrollToItem(self.table.item(row, 0))
        self.table.setFocus()

    def _selected_decision(self) -> Optional[TriageDecision]:
        row = self.table.currentRow()
        if 0 <= row < len(self._filtered_decisions):
            return self._filtered_decisions[row]
        return None

    def _on_row_selected(self) -> None:
        dec = self._selected_decision()
        if dec is None:
            self.preview_jp.set_image_path(None)
            self.preview_ref.set_image_path(None)
            self.preview_existing.set_image_path(None)
            self.preview_en.set_image_path(None)
            self.ref_preview_slot.hide()
            self.existing_preview_slot.hide()
            self.en_preview_slot.show()
            self.btn_approve_one.setEnabled(False)
            self.btn_reject_one.setEnabled(False)
            self.btn_add_override.setEnabled(False)
            return

        is_serif = self.active_module_id == "serif"
        if not self.preview_jp.set_image_path(dec.jp_path) and dec.jp_path and self.active_module_id != "caravan":
            self.jp_bar.inspect_failure(self.config, dec.jp_path)
        out_path = getattr(dec, "output_path", None)
        out_exists = bool(out_path and out_path.is_file())
        out_res = out_path.resolve() if out_exists and out_path is not None else None
        if is_serif:
            self.jp_preview_title.setText(f"JP Datamine ({dec.jp_dimensions})")
            active_path = getattr(dec, "active_en_path", None)
            active_exists = bool(active_path and active_path.is_file())
            active_res = active_path.resolve() if active_exists and active_path is not None else None
            ref_path = getattr(dec, "reference_path", None)
            src_path = getattr(dec, "source_en_path", None)

            if ref_path and ref_path.is_file() and ref_path.resolve() not in {active_res, out_res}:
                ref_label = getattr(dec, "reference_label", "") or getattr(dec, "en_source_label", "") or "Original"
                ref_dims = getattr(dec, "reference_dimensions", "") or getattr(dec, "en_dimensions", "") or "—"
                self.ref_preview_title.setText(f"Global Datamine — {ref_label} ({ref_dims})")
                self.preview_ref.set_image_path(ref_path)
                self.ref_preview_slot.show()
            elif src_path and src_path.is_file() and src_path.resolve() not in {active_res, out_res}:
                src_label = getattr(dec, "en_source_label", "") or "EN Reference"
                src_dims = getattr(dec, "en_dimensions", "") or "—"
                self.ref_preview_title.setText(f"EN Reference — {src_label} ({src_dims})")
                self.preview_ref.set_image_path(src_path)
                self.ref_preview_slot.show()
            else:
                self.preview_ref.set_image_path(None)
                self.ref_preview_slot.hide()

            if active_exists and active_path is not None and active_res != out_res:
                act_label = getattr(dec, "active_en_label", "") or "Installed"
                act_dims = getattr(dec, "active_en_dimensions", "") or "—"
                self.existing_preview_title.setText(f"Existing — {act_label} ({act_dims})")
                self.preview_existing.set_image_path(active_path)
                self.existing_preview_slot.show()
            else:
                self.preview_existing.set_image_path(None)
                self.existing_preview_slot.hide()

            self.preview_en.set_image_path(out_path if out_exists else None)
            if out_exists:
                self.en_preview_slot.show()
            elif self.ref_preview_slot.isVisible() or self.existing_preview_slot.isVisible():
                self.en_preview_slot.hide()
            else:
                self.en_preview_slot.show()
        else:
            self.ref_preview_slot.hide()
            self.existing_preview_slot.hide()
            self.preview_ref.set_image_path(None)
            self.preview_existing.set_image_path(None)
            self.en_preview_slot.show()
            en_target = out_path if out_exists else dec.source_en_path
            if self.active_module_id == "caravan":
                en_target = en_target or dec.active_en_path
                self.en_preview_title.setText(dec.target_text_en or dec.mapping_status.title())
                self.preview_meta_lbl.setText(f"{dec.texture_id:06d} · {dec.reason}")
                self.btn_approve_one.setText("Approve & Promote Selected")
                self.btn_approve_one.setEnabled(bool(dec.draft_rendered and out_exists))
                self.preview_en.set_image_path(en_target)
                return
            self.preview_en.set_image_path(en_target)

        if (is_serif and dec.dimension_action in {
                "SQUEEZE", "WIDTH_SQUEEZE", "TWO_LINE_UNWRAPPED", "EDGE_CLEANED",
                "ENLARGED", "RESIZED", "REFRAME_REVIEW", "OVER_LIMIT_PROPOSAL",
            } and not dec.draft_rendered and dec.output_path and dec.output_path.is_file()):
            if getattr(dec, "limit_exceeded", False):
                self.en_preview_title.setText(
                    f"Product — OVER_LIMIT_PROPOSAL · Squash {dec.scale_x * 100:.1f}% · "
                    f"Resize {getattr(dec, 'resize_scale', 1.0) * 100:.1f}% · manual review (→ Re_Fit/)"
                )
                self.btn_approve_one.setText("Approve Proposal → Re_Fit/")
            else:
                self.en_preview_title.setText(
                    f"Product — EN Squash {dec.scale_x * 100:.1f}% · Resize "
                    f"{getattr(dec, 'resize_scale', 1.0) * 100:.1f}% (→ Re_Fit/)"
                )
                self.btn_approve_one.setText("Approve → Re_Fit/")
            can_approve = True
        elif dec.draft_rendered and dec.output_path and dec.output_path.is_file():
            if getattr(dec, "limit_exceeded", False):
                self.en_preview_title.setText(
                    "Product — OVER_LIMIT_PROPOSAL — draft · manual review (→ Re_Image/)"
                    if is_serif else "OVER_LIMIT_PROPOSAL — draft · manual review (→ Re_Image/)"
                )
                self.btn_approve_one.setText("Approve Proposal → Re_Image/")
            else:
                self.en_preview_title.setText(
                    f"Product — Draft Rendered ({dec.jp_dimensions}) (→ Re_Image/)"
                    if is_serif else "EN Draft Rendered (→ Re_Image/)"
                )
                self.btn_approve_one.setText("Approve → Re_Image/")
            can_approve = True
        elif dec.bucket == BUCKET_NEEDS_RECOLOR and dec.output_path and dec.output_path.is_file():
            self.en_preview_title.setText("EN 2D LUT Recolored (→ Re_Color/)")
            self.btn_approve_one.setText("Approve → Re_Color/")
            can_approve = True
        elif dec.bucket == BUCKET_EXACT_MATCH and dec.output_path and dec.output_path.is_file():
            self.en_preview_title.setText(
                f"Product — Staged Exact Match ({dec.jp_dimensions}) (→ Global/ Add-Only)"
                if is_serif else "EN Staged Exact Match (→ Global/ Add-Only)"
            )
            self.btn_approve_one.setText("Approve → Global/ (Add-Only)")
            can_approve = True
        else:
            self.en_preview_title.setText("Product" if is_serif else "EN Active Reference")
            self.btn_approve_one.setText("Approve & Promote Selected")
            can_approve = False

        if dec.active_en_path:
            self.btn_approve_one.setText("Already installed (review only)")
        self.btn_approve_one.setEnabled(can_approve and not dec.active_en_path)
        self.btn_reject_one.setEnabled(bool(dec.output_path and dec.output_path.is_file()))
        if is_serif:
            self.btn_add_override.setEnabled(dec.unit_id is not None)
            uid = dec.unit_id if dec.unit_id is not None else dec.texture_id
            var_tag = f"_{dec.variant}" if dec.variant and dec.variant != "base" else "base"
            self.preview_meta_lbl.setText(
                f"Unit {uid} ({var_tag} • {dec.variant_label}) | {dec.unit_name or '(Unknown)'} | "
                f"{dec.jp_dimensions} | {dec.reason}"
            )
        else:
            self.btn_add_override.setEnabled(dec.mapping_status == "UNMAPPED_JP_NAME" or bool(dec.unit_name_jp))
            pad_note = f" | Padded {dec.padding_offset}" if dec.padded else ""
            self.preview_meta_lbl.setText(
                f"ID {dec.texture_id} | {dec.unit_name or '(Unmapped)'} | {dec.target_style} | "
                f"{dec.jp_dimensions}{pad_note} | {dec.reason}"
            )

    def _set_preview_zoom(self, mode: str) -> None:
        self.preview_jp.set_zoom_mode(mode)
        self.preview_ref.set_zoom_mode(mode)
        self.preview_existing.set_zoom_mode(mode)
        self.preview_en.set_zoom_mode(mode)

    def _approve_selected_item(self) -> None:
        dec = self._selected_decision()
        if dec is None:
            return
        if self.active_module_id == "caravan":
            self._promote_caravan([dec] if dec.draft_rendered else [])
            return
        module = self.registry.get(self.active_module_id)
        assert isinstance(module, (NameTextureModule, SerifTextureModule))
        try:
            dest = module.approve_single(self.config, dec)
            self._log(f"Approved {dec.filename} -> {dest}")
            self.refresh_preflight()
        except Exception as err:
            QMessageBox.critical(self, "Approve Failed", str(err))

    def _reject_selected_item(self) -> None:
        dec = self._selected_decision()
        if dec is None or dec.output_path is None:
            return
        module = self.registry.get(self.active_module_id)
        assert isinstance(module, (NameTextureModule, SerifTextureModule))
        try:
            module.reject_staged(self.config, dec.output_path)
            self._log(f"Rejected & removed staged file: {dec.output_path}")
            self.preview_en.set_image_path(None)
            self.btn_approve_one.setEnabled(False)
            self.btn_reject_one.setEnabled(False)
        except Exception as err:
            QMessageBox.critical(self, "Reject Failed", str(err))

    def _add_override_for_selected(self) -> None:
        dec = self._selected_decision()
        if dec is None:
            return
        if self.active_module_id == "serif":
            if dec.mapping_status == "NO_METADATA":
                uid = dec.unit_id if dec.unit_id is not None else dec.texture_id
                QMessageBox.information(
                    self, "Missing Serif metadata",
                    f"Unit {uid} was missing from the Master DB used for this run. "
                    "Quria cannot apply an English override to this row.\n\n"
                    "Check JP sources, then choose Switch to Kyouka DB or Update JP sources if offered. "
                    "Choose Run Pipeline with the updated Master DB before editing the text.",
                )
                return
            if dec.unit_id is None:
                return
            dlg = SerifOverrideDialog(dec, parent=self, config=self.config)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            en_val, jp_val = dlg.values()
            if not en_val:
                return
            ovr_path = self.config.serif_overrides_path or (self.config.base_dir / "serif_overrides.json")
            saved = add_serif_override(ovr_path, dec.unit_id, dec.variant or "base", en_val, jp_val)
            self.row_serif_overrides.local_edit.setText(str(saved))
            self._invalidate_tl()
            self._log(
                f"Saved Serif override {dec.unit_id} ({dec.variant or 'base'}) -> {en_val!r} in {saved}. "
                "Re-run Serif pipeline to render draft."
            )
            return

        jp_token = dec.unmapped_tokens[0] if dec.unmapped_tokens else dec.unit_name_jp
        if not jp_token:
            return
        en_val, ok = QInputDialog.getText(
            self,
            "Add JP → EN Character Override",
            f"Enter canonical English spelling for JP name '{jp_token}':",
        )
        if not ok or not en_val.strip():
            return
        ovr_path = self.config.name_overrides_path or (self.config.base_dir / "name_overrides.json")
        saved = add_jp_override(ovr_path, jp_token, en_val.strip())
        self.row_overrides.local_edit.setText(str(saved))
        self._log(f"Saved override '{jp_token}' -> '{en_val.strip()}' in {saved}. Re-run pipeline to apply.")


def launch_gui(config_path: Optional[Path] = None) -> int:
    """Entry point for `quria gui` / `quria-gui`."""
    app = QApplication.instance() or QApplication(sys.argv)
    window = QuriaMainWindow(config_path=config_path)
    window.show()
    return int(app.exec())
