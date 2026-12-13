"""Quria: PriconneRe:TL Texture Studio — Main PySide6 Desktop Window (by Cornelia)."""

from __future__ import annotations

import sys
from collections import Counter
from copy import deepcopy
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QGridLayout,
    QSizePolicy,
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
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from quria import APP_AUTHOR, APP_BRANDING, APP_TITLE, __version__
from quria.cli.main import build_cli_command
from quria.core.config import QuriaConfig, init_default_config, load_config, save_config
from quria.core.name_resolver import add_jp_override
from quria.core.plugin import (
    BUCKET_EXACT_MATCH,
    BUCKET_EXISTING,
    BUCKET_MISSING_MASTER,
    BUCKET_NEEDS_RECOLOR,
    BUCKET_SPECIAL_STYLE,
    PromoteResult,
    RunResult,
    TriageDecision,
)
from quria.core.validator import ValidationSummary
from quria.gui.theme import COLOR_GOLD, COLOR_GREEN, COLOR_MUTED, COLOR_PINK, COLOR_RED, QURIA_STYLESHEET
from quria.gui.widgets import CheckerboardImageWidget, SourcePickerRow, SummaryBadgeButton
from quria.gui.workers import TaskWorker
from quria.modules import NameTextureModule, SerifTextureModule, create_default_registry
from quria.modules.name.qc import build_name_qc, render_qc_html, set_qc_selection


class QuriaMainWindow(QMainWindow):
    """Main desktop studio window for Quria: PriconneRe:TL Texture Studio."""

    def __init__(self, config_path: Optional[Path] = None) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_BRANDING} (v{__version__})")
        self.resize(1380, 860)

        self.registry = create_default_registry()
        self.config: QuriaConfig = QuriaConfig()
        self.decisions: list[TriageDecision] = []
        self._filtered_decisions: list[TriageDecision] = []
        self._active_filter: str = "ALL"
        self._worker: Optional[TaskWorker] = None
        self.qc_rows: list[dict[str, str]] = []
        self.qc_gallery_path: Optional[Path] = None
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

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 1. Header Bar with Branding & Mode Switcher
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

        # Mode Switcher (Name active / Serif ready)
        mode_lbl = QLabel("Mode:")
        mode_lbl.setStyleSheet(f"color: {COLOR_MUTED}; font-weight: 600;")
        self.btn_mode_name = QPushButton("Name  ● Active")
        self.btn_mode_name.setObjectName("ModeActive")
        self.btn_mode_name.clicked.connect(lambda: self._switch_mode("name"))
        self.btn_mode_serif = QPushButton("Serif  ○ Ready")
        self.btn_mode_serif.setObjectName("ModeInactive")
        self.btn_mode_serif.clicked.connect(lambda: self._switch_mode("serif"))
        header_layout.addWidget(mode_lbl)
        header_layout.addWidget(self.btn_mode_name)
        header_layout.addWidget(self.btn_mode_serif)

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
        btn_save_cfg = QPushButton("Save config.json")
        btn_save_cfg.clicked.connect(self._save_config_dialog)
        btn_init_cfg = QPushButton("Init Default")
        btn_init_cfg.clicked.connect(self._init_config_dialog)
        header_layout.addWidget(btn_load_cfg)
        header_layout.addWidget(btn_save_cfg)
        header_layout.addWidget(btn_init_cfg)

        main_layout.addWidget(header)

        # 2. Main Splitter (Left Config Drawer | Center Workspace)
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
        self.row_jp_dir = SourcePickerRow("Datamine root (JP)", is_dir=True)
        self.row_global_datamine = SourcePickerRow("Global original (EN)", is_dir=True, show_cdn=False)
        self.row_global_datamine.local_edit.setPlaceholderText("Optional: en_texture/unit")
        self.row_name_dict = SourcePickerRow("1_Names.txt Dictionary", file_filter="Text Files (*.txt);;All (*.*)")
        self.row_va_dict = SourcePickerRow("2_Voice Actress.txt Dictionary", file_filter="Text Files (*.txt);;All (*.*)")
        self.row_unit_fb = SourcePickerRow("unit_names.txt Fallback", file_filter="Text Files (*.txt);;All (*.*)")
        self.row_overrides = SourcePickerRow("name_overrides.json", show_cdn=False, file_filter="JSON (*.json);;All (*.*)")
        self.row_font = SourcePickerRow("Draft Font Override (.ttf/.otf)", show_cdn=False, file_filter="Fonts (*.ttf *.otf);;All (*.*)")
        for row in (
            self.row_master_db,
            self.row_jp_dir,
            self.row_global_datamine,
            self.row_name_dict,
            self.row_va_dict,
            self.row_unit_fb,
            self.row_overrides,
            self.row_font,
        ):
            row.changed.connect(self._on_config_edited)
            src_l.addWidget(row)
        left_layout.addWidget(src_group)

        out_group = QGroupBox("Outputs & Protected Folders")
        out_l = QVBoxLayout(out_group)
        self.row_en_dir = SourcePickerRow("Translation repository root", is_dir=True, show_cdn=False)
        self.row_work_dir = SourcePickerRow("Name work dir (Serif auto)", is_dir=True, show_cdn=False)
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

        # Center Stacked Workspace (0 = Name Active, 1 = Serif Ready)
        self.center_stack = QStackedWidget()
        self.name_tabs = QTabWidget()
        self.name_tabs.addTab(self._build_name_workspace(), "Name Pipeline")
        self.name_tabs.addTab(self._build_qc_workspace(), "Quality Control (QC)")
        self.center_stack.addWidget(self.name_tabs)
        self.center_stack.addWidget(self._build_serif_workspace())
        splitter.addWidget(self.center_stack)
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

    def _build_name_workspace(self) -> QWidget:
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
        mode_row.addWidget(QLabel("Classification:"))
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
        layout.addLayout(mode_row)

        # Triage Summary Badges + Search
        badges_row = QGridLayout()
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
        ):
            btn = SummaryBadgeButton(key, label, self._set_bucket_filter)
            self.badge_buttons[key] = btn
            index = len(self.badge_buttons) - 1
            badges_row.addWidget(btn, index // 4, index % 4)
        self.badge_buttons["ALL"].set_active(True)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter ID, EN/JP name, VA, folder...")
        self.search_input.setMinimumWidth(120)
        self.search_input.textChanged.connect(self._apply_table_filter)
        badges_row.addWidget(self.search_input, 2, 0, 1, 4)
        layout.addLayout(badges_row)

        # Vertical Splitter: Triage Table | Live Checkerboard Side-by-Side Preview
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
        vsplit.addWidget(self.table)

        # Side-by-Side Checkerboard Preview Pane
        preview_group = QGroupBox("Live Side-by-Side Checkerboard Preview (JP vs EN)")
        prev_l = QVBoxLayout(preview_group)

        meta_row = QHBoxLayout()
        self.preview_meta_lbl = QLabel("Select a texture row to inspect JP vs EN transparency, glow, and metadata.")
        self.preview_meta_lbl.setStyleSheet(f"color: {COLOR_MUTED};")
        meta_row.addWidget(self.preview_meta_lbl, 1)

        for zoom_label, mode in (("Fit", "fit"), ("1x", "1x"), ("2x", "2x")):
            zbtn = QPushButton(zoom_label)
            zbtn.setFixedWidth(40)
            zbtn.clicked.connect(lambda _=False, m=mode: self._set_preview_zoom(m))
            meta_row.addWidget(zbtn)
        prev_l.addLayout(meta_row)

        compare_row = QHBoxLayout()
        jp_col = QVBoxLayout()
        jp_lbl = QLabel("JP Datamine Source")
        jp_lbl.setStyleSheet(f"color: {COLOR_MUTED}; font-weight: 600;")
        self.preview_jp = CheckerboardImageWidget("No JP preview")
        jp_col.addWidget(jp_lbl)
        jp_col.addWidget(self.preview_jp, 1)

        en_col = QVBoxLayout()
        self.en_preview_title = QLabel("EN Staged / Reference")
        self.en_preview_title.setStyleSheet(f"color: {COLOR_GOLD}; font-weight: 600;")
        self.preview_en = CheckerboardImageWidget("No EN asset yet")
        en_col.addWidget(self.en_preview_title)
        en_col.addWidget(self.preview_en, 1)

        compare_row.addLayout(jp_col, 1)
        compare_row.addLayout(en_col, 1)
        prev_l.addLayout(compare_row, 1)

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

        vsplit.addWidget(preview_group)
        vsplit.setSizes([340, 290])
        layout.addWidget(vsplit, 1)
        return panel

    def _build_qc_workspace(self) -> QWidget:
        """Independent official-vs-Quria Name/VA comparison, never a promotion."""
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 10, 12, 10)
        notice = QLabel(
            "RENDERER BENCHMARK: independently generate Name + VA for the same original Global IDs "
            "and compare at identical dimensions. No exact-copy or recolor, no pipeline required. "
            "Repeat after renderer changes; each completed run is saved for comparison. "
            "Repository Global is used only as a labelled fallback. No active assets are modified."
        )
        notice.setWordWrap(True)
        layout.addWidget(notice)

        controls = QHBoxLayout()
        self.qc_id_filter = QLineEdit()
        self.qc_id_filter.setPlaceholderText("Optional IDs, e.g. 1070,1182; blank = all official")
        self.btn_qc_generate = QPushButton("Generate / Regenerate QC + HTML")
        self.btn_qc_generate.setObjectName("PrimaryBtn")
        self.btn_qc_generate.clicked.connect(self._generate_qc_async)
        controls.addWidget(self.qc_id_filter, 1)
        controls.addWidget(self.btn_qc_generate)
        self.btn_qc_open_html = QPushButton("Open QC HTML")
        self.btn_qc_open_html.setEnabled(False)
        self.btn_qc_open_html.clicked.connect(self._open_qc_html)
        controls.addWidget(self.btn_qc_open_html)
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

        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.qc_table)
        previews = QGroupBox("Same-ID comparison (transparent checkerboard)")
        preview_layout = QVBoxLayout(previews)
        pics = QHBoxLayout()
        left = QVBoxLayout()
        self.qc_reference_label = QLabel("Original Global / labelled fallback")
        left.addWidget(self.qc_reference_label)
        self.qc_official_preview = CheckerboardImageWidget("Select a QC row")
        left.addWidget(self.qc_official_preview, 1)
        right = QVBoxLayout()
        right.addWidget(QLabel("Quria freshly rendered candidate"))
        self.qc_candidate_preview = CheckerboardImageWidget("Generate QC first")
        right.addWidget(self.qc_candidate_preview, 1)
        pics.addLayout(left, 1)
        pics.addLayout(right, 1)
        preview_layout.addLayout(pics, 1)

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
        split.addWidget(previews)
        split.setSizes([300, 300])
        layout.addWidget(split, 1)
        return panel

    def _run_quality_control_all(self) -> None:
        self.name_tabs.setCurrentIndex(1)
        self.qc_id_filter.clear()
        self._generate_qc_async()

    def _open_qc_history(self) -> None:
        root = self.config.work_path_for("name") / "reports" / "QC" / "runs"
        if not root.is_dir():
            QMessageBox.information(self, "QC History", "Generate a QC run first.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(root.resolve())))

    def _generate_qc_async(self) -> None:
        self._sync_config_from_fields()
        raw = self.qc_id_filter.text().strip()
        ids = None
        if raw:
            try:
                ids = {int(token.strip()) for token in raw.split(",")}
                if not ids or any(value <= 0 for value in ids):
                    raise ValueError()
            except ValueError:
                QMessageBox.warning(self, "QC ID filter", "Enter comma-separated positive numeric IDs.")
                return
        cfg = deepcopy(self.config)
        embed_images = self.chk_embed_html.isChecked()
        module = self.registry.get("name")
        assert isinstance(module, NameTextureModule)
        self.btn_qc_keep.setEnabled(False)
        self.btn_qc_propose.setEnabled(False)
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
        self.qc_table.setRowCount(len(self.qc_rows))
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

    def _on_qc_row_selected(self) -> None:
        row = self.qc_table.currentRow()
        if not (0 <= row < len(self.qc_rows)):
            self.qc_official_preview.set_image_path(None)
            self.qc_candidate_preview.set_image_path(None)
            self.btn_qc_keep.setEnabled(False)
            self.btn_qc_propose.setEnabled(False)
            return
        record = self.qc_rows[row]
        reference = Path(record.get("reference_snapshot") or record["reference_path"])
        self.qc_reference_label.setText("Original Global datamine" if record.get("reference_origin") == "EXTERNAL_GLOBAL"
                                        else "Repository Global fallback (may be edited)")
        candidate = Path(record["candidate_path"]) if record["candidate_path"] else None
        self.qc_official_preview.set_image_path(reference)
        self.qc_candidate_preview.set_image_path(candidate)
        self.btn_qc_keep.setEnabled(True)
        self.btn_qc_propose.setEnabled(record["status"] == "RENDERED")

    def _set_qc_choice(self, choice: str) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        row = self.qc_table.currentRow()
        if not (0 <= row < len(self.qc_rows)):
            return
        record = self.qc_rows[row]
        try:
            path = set_qc_selection(self.config, int(record["texture_id"]), choice)
        except Exception as err:
            QMessageBox.critical(self, "QC decision failed", str(err))
            return
        record["selection"] = choice
        self.qc_table.item(row, 5).setText(choice)
        self._log(f"QC {record['texture_id']}: {choice} recorded at {path} (no active files touched).")

    def _build_serif_workspace(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)

        card = QGroupBox("Serif Module (Catchphrase Textures — Ready for Cloning)")
        cl = QVBoxLayout(card)
        intro = QLabel(
            "Quria's core infrastructure (movable config.json, CDN cache fetcher, schema-adaptive SQLite DB, "
            "Global/Manual protected-folder guards, 2D LUT engine, and Base64 portable HTML gallery) is already "
            "decoupled behind the TextureModule plugin interface."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet("font-size: 13px; color: #DCE6F7;")
        cl.addWidget(intro)

        roadmap_text = "\n".join(SerifTextureModule.roadmap_items())
        roadmap_lbl = QLabel(roadmap_text)
        roadmap_lbl.setWordWrap(True)
        roadmap_lbl.setStyleSheet(
            f"background: #131924; border: 1px solid #2B364B; border-radius: 8px; padding: 12px; color: {COLOR_GOLD};"
        )
        cl.addWidget(roadmap_lbl)

        self.serif_preflight_lbl = QLabel("Preflight status will inspect unit_profile.catch_copy when master.db is set.")
        self.serif_preflight_lbl.setWordWrap(True)
        self.serif_preflight_lbl.setStyleSheet(f"color: {COLOR_MUTED};")
        cl.addWidget(self.serif_preflight_lbl)

        btn_back = QPushButton("Switch Back to Active Name Module")
        btn_back.setObjectName("PrimaryBtn")
        btn_back.clicked.connect(lambda: self._switch_mode("name"))
        cl.addWidget(btn_back, alignment=Qt.AlignmentFlag.AlignLeft)

        layout.addWidget(card)
        layout.addStretch(1)
        return panel

    def _switch_mode(self, module_id: str) -> None:
        key = "serif" if module_id == "serif" else "name"
        self.config.active_module = key
        is_name = key == "name"
        self.center_stack.setCurrentIndex(0 if is_name else 1)
        self.btn_mode_name.setObjectName("ModeActive" if is_name else "ModeInactive")
        self.btn_mode_serif.setObjectName("ModeInactive" if is_name else "ModeActive")
        for btn in (self.btn_mode_name, self.btn_mode_serif):
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self.refresh_preflight()
        self._refresh_cli_strip()

    def _populate_fields_from_config(self) -> None:
        s = self.config.sources
        o = self.config.outputs
        opt = self.config.options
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
        self.row_font.set_values(s.font_path)
        self.row_en_dir.set_values(o.active_en_dir)
        self.row_work_dir.set_values(o.work_dir)
        self.chk_pad.setChecked(opt.pad_canvas)
        self.chk_embed_html.setChecked(opt.embed_gallery_images)

    def _sync_config_from_fields(self) -> None:
        s = self.config.sources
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
        s.font_path = self.row_font.local_value()

        self.config.outputs.active_en_dir = self.row_en_dir.local_value()
        self.config.outputs.work_dir = self.row_work_dir.local_value() or "_work/quria_name"
        self.config.options.pad_canvas = self.chk_pad.isChecked()
        self.config.options.embed_gallery_images = self.chk_embed_html.isChecked()

    def _on_config_edited(self) -> None:
        self._sync_config_from_fields()
        self.refresh_preflight()
        self._refresh_cli_strip()

    def refresh_preflight(self) -> None:
        self._sync_config_from_fields()
        module = self.registry.get(self.config.active_module)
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
            "jp_textures": self.row_jp_dir,
            "global_datamine_root": self.row_global_datamine,
            "name_dictionary": self.row_name_dict,
            "va_dictionary": self.row_va_dict,
            "unit_names_fallback": self.row_unit_fb,
            "name_overrides": self.row_overrides,
            "font_path": self.row_font,
            "active_en_dir": self.row_en_dir,
            "work_dir": self.row_work_dir,
        }
        for key, widget in mapping.items():
            item = by_key.get(key)
            if item is not None:
                widget.set_status(item.status, item.detail)

        if "global_datamine_root" in by_key:
            item = by_key["global_datamine_root"]
            mode = "Reference audit" if self.config.reference_audit else "Incremental"
            source = "External Global originals" if item.status == "OK" else "Repository Global fallback (may be edited)"
            self.reference_status_lbl.setText(f"{mode} | {source}")
            self.reference_status_lbl.setToolTip(item.detail)
        if "global_guard" in by_key:
            self.lock_global_lbl.setText(f"🔒 {by_key['global_guard'].label} — {by_key['global_guard'].detail}")
        if "manual_guard" in by_key:
            self.lock_manual_lbl.setText(f"🔒 {by_key['manual_guard'].label} — {by_key['manual_guard'].detail}")
        if "serif_catch_copy" in by_key:
            self.serif_preflight_lbl.setText(
                f"Serif DB Check: [{by_key['serif_catch_copy'].status}] {by_key['serif_catch_copy'].detail}"
            )

        self.preflight_pill.setToolTip("\n".join(report.summary_lines()))
        if report.ok:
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
        cmd = build_cli_command(
            self.config,
            subcommand="run",
            apply_stage=self.chk_apply_stage.isChecked(),
            recolor=self.chk_recolor.isChecked(),
            render_drafts=self.chk_drafts.isChecked(),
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
        self.config.normalize_shared_roots()
        saved = save_config(self.config, Path(chosen))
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
            self.refresh_preflight()
            self._refresh_cli_strip()
            self._log(f"Initialized starter config ({cfg_p}) and overrides ({ovr_p}).")
        except Exception as err:
            QMessageBox.critical(self, "Init Config Error", str(err))

    def _start_worker(self, task_name: str, fn) -> None:
        if self._worker is not None and self._worker.isRunning():
            QMessageBox.information(self, "Task Running", "Please wait for the active background task to finish.")
            return
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setFormat(f"Running: {task_name}...")
        self._set_action_buttons_enabled(False)
        self._worker = TaskWorker(task_name, fn, parent=self)
        self._worker.finished_ok.connect(self._on_worker_success)
        self._worker.failed.connect(self._on_worker_error)
        self._worker.start()

    def _set_action_buttons_enabled(self, enabled: bool) -> None:
        for btn in (
            self.btn_preflight,
            self.btn_run,
            self.btn_validate,
            self.btn_promote_all,
            self.btn_export_html,
            self.btn_export_light_html,
            self.btn_qc_generate,
            self.btn_run_quality_control,
            self.btn_mode_name,
            self.btn_mode_serif,
        ):
            btn.setEnabled(enabled)

    def _run_pipeline_async(self) -> None:
        self._sync_config_from_fields()
        module = self.registry.get("name")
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
        render_drafts = self.chk_drafts.isChecked()
        embed = self.chk_embed_html.isChecked()
        cfg = self.config

        self._log("Starting Name texture pipeline...")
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
        module = self.registry.get("name")
        cfg = self.config
        self._log("Running fail-fast QA validation...")
        self._start_worker("validate", lambda: module.validate(cfg, check_git_clean=True))

    def _run_promote_all_async(self) -> None:
        self._sync_config_from_fields()
        reply = QMessageBox.question(
            self,
            "Confirm Promotion",
            "Promote staged assets into active provenance folders?\n\n"
            "• Staged_Exact_Match/  → Global/ (STRICT ADD-ONLY)\n"
            "• Needs_Review_Recolored/ → Re_Color/\n"
            "• Draft_Rendered/ → Re_Image/\n"
            "• Manual/ remains strictly read-only.",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        module = self.registry.get("name")
        cfg = self.config
        self._log("Promoting approved staged assets...")
        self._start_worker("promote", lambda: module.promote(cfg, apply_changes=True, fan_out=True))

    def _run_export_html_async(self, embed: bool) -> None:
        self._sync_config_from_fields()
        module = self.registry.get("name")
        cfg = self.config
        report = module.preflight(cfg)
        if not report.ok:
            QMessageBox.warning(self, "Invalid Name inputs", "\n".join(report.summary_lines()))
            return
        label = "Self-Contained Base64 HTML" if embed else "Lightweight Relative HTML"
        self._log(f"Exporting {label} + contact sheets...")
        self._start_worker("preview", lambda: module.build_previews(cfg, embed_images=embed))

    def _on_worker_success(self, task_name: str, result: object) -> None:
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(1)
        self.progress_bar.setFormat(f"Completed: {task_name}")
        self._set_action_buttons_enabled(True)

        if task_name == "name_qc" and isinstance(result, dict):
            self.qc_rows = result["rows"]
            self.qc_gallery_path = Path(result["gallery"])
            self.btn_qc_open_html.setEnabled(self.qc_gallery_path.is_file())
            self._fill_qc_table()
            self._log(
                f"Name QC generated: {result['rendered']}/{result['total']} candidate(s), "
                f"HTML: {result['gallery']}"
            )
            self._show_report_dialog(
                "QC ready", self.qc_gallery_path,
                f"Rendered {result['rendered']} of {result['total']} reference assets. "
                f"Archived run: {result['run_id']}. Original files unchanged.",
            )
        elif task_name == "run" and isinstance(result, RunResult):
            self.decisions = result.decisions
            self.name_gallery_path = Path(result.reports["gallery"])
            self.btn_open_name_html.setEnabled(self.name_gallery_path.is_file())
            self._update_badges_and_table()
            self._log(
                f"Run complete ({result.schema_kind}) — {len(result.decisions)} textures scanned, "
                f"{result.unmapped_count} unmapped JP. Gallery: {result.reports['gallery']}"
            )
            if result.unmapped_count > 0:
                QMessageBox.warning(
                    self,
                    "Unmapped JP Character Names Detected",
                    f"{result.unmapped_count} unit(s) in master.db could not be mapped to English and were "
                    "safely skipped from draft rendering.\n\nFilter by 'Unmapped JP' and click "
                    "'Add JP → EN Override…' to map them.",
                )
        elif task_name == "validate" and isinstance(result, ValidationSummary):
            self._log(
                f"QA PASSED — unique={result.unique_active_filenames}, va_parity={result.va_parity_checked}, "
                f"exact={result.staged_exact_count}, recolor={result.staged_recolor_count}, "
                f"drafts={result.draft_rendered_count}, unmapped={result.unmapped_jp_count}"
            )
            QMessageBox.information(self, "QA Validation Passed", "All Quria safety and Round 6A QA checks passed!")
        elif task_name == "promote" and isinstance(result, PromoteResult):
            self._log(
                f"Promote complete — Global(add-only)={len(result.promoted_global)}, "
                f"Re_Color={len(result.promoted_recolor)}, Re_Image={len(result.promoted_reimage)}, "
                f"fan_out={len(result.fanned_out)}, skipped={len(result.skipped)}"
            )
            self.refresh_preflight()
        elif task_name == "preview" and isinstance(result, dict):
            self.name_gallery_path = Path(result["gallery"])
            self.btn_open_name_html.setEnabled(self.name_gallery_path.is_file())
            self._log(f"Exported gallery HTML: {self.name_gallery_path}")
            self._show_report_dialog("Gallery Exported", self.name_gallery_path,
                                     "Name pipeline review gallery is ready.")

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
        unmapped_n = sum(1 for d in self.decisions if d.mapping_status == "UNMAPPED_JP_NAME")

        self.badge_buttons["ALL"].set_count(len(self.decisions))
        self.badge_buttons[BUCKET_EXACT_MATCH].set_count(counts[BUCKET_EXACT_MATCH])
        self.badge_buttons[BUCKET_NEEDS_RECOLOR].set_count(counts[BUCKET_NEEDS_RECOLOR])
        self.badge_buttons["DRAFT_RENDERED"].set_count(draft_n)
        self.badge_buttons[BUCKET_MISSING_MASTER].set_count(counts[BUCKET_MISSING_MASTER])
        self.badge_buttons["UNMAPPED_JP"].set_count(unmapped_n)
        self.badge_buttons[BUCKET_SPECIAL_STYLE].set_count(counts[BUCKET_SPECIAL_STYLE])
        self.badge_buttons[BUCKET_EXISTING].set_count(counts[BUCKET_EXISTING])
        self._apply_table_filter()

    def _set_bucket_filter(self, key: str) -> None:
        self._active_filter = key
        for k, btn in self.badge_buttons.items():
            btn.set_active(k == key)
        self._apply_table_filter()

    def _apply_table_filter(self) -> None:
        query = self.search_input.text().strip().lower()
        filtered: list[TriageDecision] = []
        for dec in self.decisions:
            if self._active_filter == "DRAFT_RENDERED":
                if not dec.draft_rendered:
                    continue
            elif self._active_filter == "UNMAPPED_JP":
                if dec.mapping_status != "UNMAPPED_JP_NAME":
                    continue
            elif self._active_filter != "ALL" and dec.bucket != self._active_filter:
                continue

            if query:
                haystack = (
                    f"{dec.texture_id} {dec.unit_name} {dec.unit_name_jp} "
                    f"{dec.folder_name} {dec.voice_en} {dec.bucket}"
                ).lower()
                if query not in haystack:
                    continue
            filtered.append(dec)

        self._filtered_decisions = filtered
        self.table.setRowCount(len(filtered))
        for row_idx, dec in enumerate(filtered):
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
                if col_idx == 8 and dec.active_en_path:
                    item.setToolTip(str(dec.active_en_path))
                self.table.setItem(row_idx, col_idx, item)

    def _selected_decision(self) -> Optional[TriageDecision]:
        row = self.table.currentRow()
        if 0 <= row < len(self._filtered_decisions):
            return self._filtered_decisions[row]
        return None

    def _on_row_selected(self) -> None:
        dec = self._selected_decision()
        if dec is None:
            self.preview_jp.set_image_path(None)
            self.preview_en.set_image_path(None)
            self.btn_approve_one.setEnabled(False)
            self.btn_reject_one.setEnabled(False)
            self.btn_add_override.setEnabled(False)
            return

        self.preview_jp.set_image_path(dec.jp_path)
        en_target = dec.output_path if (dec.output_path and dec.output_path.is_file()) else dec.source_en_path
        self.preview_en.set_image_path(en_target)

        if dec.draft_rendered and dec.output_path and dec.output_path.is_file():
            self.en_preview_title.setText("EN Draft Rendered (→ Re_Image/)")
            self.btn_approve_one.setText("Approve → Re_Image/")
            can_approve = True
        elif dec.bucket == BUCKET_NEEDS_RECOLOR and dec.output_path and dec.output_path.is_file():
            self.en_preview_title.setText("EN 2D LUT Recolored (→ Re_Color/)")
            self.btn_approve_one.setText("Approve → Re_Color/")
            can_approve = True
        elif dec.bucket == BUCKET_EXACT_MATCH and dec.output_path and dec.output_path.is_file():
            self.en_preview_title.setText("EN Staged Exact Match (→ Global/ Add-Only)")
            self.btn_approve_one.setText("Approve → Global/ (Add-Only)")
            can_approve = True
        else:
            self.en_preview_title.setText("EN Active Reference")
            self.btn_approve_one.setText("Approve & Promote Selected")
            can_approve = False

        if dec.active_en_path:
            self.btn_approve_one.setText("Already installed (review only)")
        self.btn_approve_one.setEnabled(can_approve and not dec.active_en_path)
        self.btn_reject_one.setEnabled(bool(dec.output_path and dec.output_path.is_file()))
        self.btn_add_override.setEnabled(dec.mapping_status == "UNMAPPED_JP_NAME" or bool(dec.unit_name_jp))

        pad_note = f" | Padded {dec.padding_offset}" if dec.padded else ""
        self.preview_meta_lbl.setText(
            f"ID {dec.texture_id} | {dec.unit_name or '(Unmapped)'} | {dec.target_style} | "
            f"{dec.jp_dimensions}{pad_note} | {dec.reason}"
        )

    def _set_preview_zoom(self, mode: str) -> None:
        self.preview_jp.set_zoom_mode(mode)
        self.preview_en.set_zoom_mode(mode)

    def _approve_selected_item(self) -> None:
        dec = self._selected_decision()
        if dec is None:
            return
        module = self.registry.get("name")
        assert isinstance(module, NameTextureModule)
        try:
            dest = module.approve_single(self.config, dec)
            self._log(f"Approved ID {dec.texture_id} -> {dest}")
            self.refresh_preflight()
        except Exception as err:
            QMessageBox.critical(self, "Approve Failed", str(err))

    def _reject_selected_item(self) -> None:
        dec = self._selected_decision()
        if dec is None or dec.output_path is None:
            return
        module = self.registry.get("name")
        assert isinstance(module, NameTextureModule)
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
        self.row_overrides.set_values(str(saved))
        self._log(f"Saved override '{jp_token}' -> '{en_val.strip()}' in {saved}. Re-run pipeline to apply.")


def launch_gui(config_path: Optional[Path] = None) -> int:
    """Entry point for `quria gui` / `quria-gui`."""
    app = QApplication.instance() or QApplication(sys.argv)
    window = QuriaMainWindow(config_path=config_path)
    window.show()
    return int(app.exec())
