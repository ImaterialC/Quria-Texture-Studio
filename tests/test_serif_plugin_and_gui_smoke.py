"""Offline tests for active Serif plugin contract and offscreen PySide6 desktop GUI smoke test."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fixtures import populate_sample_workspace, write_solid_rgba_png
from quria.core.config import save_config
from quria.modules import SerifTextureModule, create_default_registry
from quria.modules.serif.text_resolver import add_serif_override

try:
    import PySide6  # noqa: F401

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


class TestSerifPluginAndGuiSmoke(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_serif_module_active_contract_and_preflight(self) -> None:
        cfg = populate_sample_workspace(self.root, raw_jp_db=False)
        registry = create_default_registry()
        serif = registry.get("serif")
        self.assertIsInstance(serif, SerifTextureModule)
        self.assertTrue(serif.is_implemented)
        self.assertEqual(serif.status_label, "ACTIVE")
        self.assertEqual(SerifTextureModule.parse_serif_filename("chara_serif_100101_03.png"), (100101, 3))
        self.assertEqual(SerifTextureModule.parse_serif_filename("chara_serif_100101.png"), (100101, None))
        self.assertIsNone(SerifTextureModule.parse_serif_filename("chara_name_1001.png"))

        report = serif.preflight(cfg)
        by_key = {item.key: item for item in report.items}
        self.assertIn("serif_catch_copy", by_key)
        self.assertEqual(by_key["serif_catch_copy"].status, "OK")
        self.assertEqual(by_key["serif_module_status"].status, "OK")

    @unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is not installed in this interpreter")
    def test_pyside6_gui_offscreen_smoke(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from quria.gui.main_window import QuriaMainWindow

        cfg = populate_sample_workspace(self.root, raw_jp_db=True, include_unmapped_jp_png=True)
        cdn_root = self.root / "CDN"
        jp_name = cdn_root / "a/unit/name"
        jp_name.parent.mkdir(parents=True)
        Path(cfg.sources.jp_textures.local_path).rename(jp_name)
        write_solid_rgba_png(cdn_root / "a/unit/serif/chara_serif_105801_01.png", 256, 64, (255, 0, 0, 255))
        repo_root = self.root / "PriconneRe-TL"
        alpha = repo_root / "src/BepInEx/Translation/en/Other/Alpha"
        alpha.mkdir(parents=True)
        Path(cfg.outputs.active_en_dir).rename(alpha / "Name")
        (alpha / "Serif").mkdir()
        cfg.sources.jp_textures.local_path = str(cdn_root)
        cfg.outputs.active_en_dir = str(repo_root)
        cfg_path = self.root / "config.json"
        save_config(cfg, cfg_path)

        app = QApplication.instance() or QApplication([])
        window = QuriaMainWindow(config_path=cfg_path)
        try:
            self.assertIn("Quria: PriconneRe:TL Texture Studio — by Cornelia", window.windowTitle())
            self.assertIn("Ready", window.preflight_pill.text())
            self.assertIn("quria run", window.cli_strip.text())
            self.assertIn("--embed-images", window.cli_strip.text())

            # Startup must construct the Name workspace before the QC workspace
            # without accessing QC controls prematurely. Each button must belong
            # to its own tab; adding it to the Name toolbar would reparent it.
            self.assertEqual(window.name_tabs.count(), 2)
            self.assertTrue(window.name_tabs.widget(0).isAncestorOf(window.btn_run))
            self.assertTrue(window.name_tabs.widget(1).isAncestorOf(window.btn_qc_generate))
            self.assertFalse(window.name_tabs.widget(0).isAncestorOf(window.btn_qc_generate))
            window.name_tabs.setCurrentIndex(1)
            self.assertEqual(window.name_tabs.currentIndex(), 1)
            self.assertTrue(window.btn_qc_generate.isEnabled())
            window._set_action_buttons_enabled(False)
            self.assertFalse(window.btn_qc_generate.isEnabled())
            self.assertFalse(window.btn_run.isEnabled())
            window._set_action_buttons_enabled(True)
            self.assertTrue(window.btn_qc_generate.isEnabled())
            self.assertTrue(window.btn_run.isEnabled())
            window.name_tabs.setCurrentIndex(0)
            window.show()
            app.processEvents()
            window.btn_toggle_drawer.click()
            self.assertTrue(window.sources_drawer.isHidden())
            self.assertEqual(window.btn_toggle_drawer.text(), "Show Sources")
            window.btn_toggle_drawer.click()
            self.assertFalse(window.sources_drawer.isHidden())
            self.assertEqual(window.btn_toggle_drawer.text(), "Hide Sources")
            self.assertTrue(window.name_tabs.widget(0).isAncestorOf(window.btn_open_name_html))
            from unittest.mock import patch
            self.assertTrue(window.btn_run_quality_control.isVisible())
            with patch.object(window, "_start_worker") as start:
                window.btn_run_quality_control.click()
                self.assertEqual(window.name_tabs.currentIndex(), 1)
                self.assertEqual(start.call_args.args[0], "name_qc")
                self.assertEqual(window.qc_id_filter.text(), "")
            window.name_tabs.setCurrentIndex(0)

            # Switch Mode Switcher to Serif and back to Name
            window._switch_mode("serif")
            self.assertEqual(window.active_module_id, "serif")
            self.assertIn("--module serif", window.cli_strip.text())
            self.assertIn("Ready", window.preflight_pill.text())
            self.assertEqual(window.row_jp_dir.local_value(), str(cdn_root))
            self.assertEqual(window.row_en_dir.local_value(), str(repo_root))
            self.assertIn(str(alpha / "Serif"), window.resolved_paths_lbl.text())
            self.assertIn(str(cdn_root / "a/unit/serif"), window.resolved_paths_lbl.text())
            self.assertFalse(window.row_serif_font.isHidden())
            self.assertFalse(window.row_serif_qc_samples.isHidden())
            self.assertEqual(window.btn_qc_open_sheets.text(), "Open Contact Sheets")
            self.assertEqual(window.qc_preview_layout.count(), 3)
            window.name_tabs.setCurrentIndex(1)
            window.qc_id_filter.setText("sample_512_short")
            window._refresh_cli_strip()
            self.assertIn("quria qc", window.cli_strip.text())
            self.assertIn("--module serif", window.cli_strip.text())
            self.assertIn("--ids sample_512_short", window.cli_strip.text())
            from unittest.mock import patch
            with patch.object(window, "_start_worker") as start:
                window._generate_qc_async()
                self.assertEqual(start.call_args.args[0], "serif_qc")
            window.qc_id_filter.clear()

            # The Serif QC success dispatch fills all three preview strips and hides
            # Official EN when the selected row is a synthetic calibration probe.
            from quria.modules.serif.layout import resolve_serif_font
            from quria.modules.serif.qc import build_serif_qc
            window.config.sources.serif_font_path = str(resolve_serif_font())
            qc_result = build_serif_qc(
                window.config,
                {"jp_dir": Path(cfg.sources.jp_textures.local_path), "master_db": None},
                qc_ids=["sample_512_short"],
                generate_contact_sheets=True,
            )
            with patch.object(window, "_show_report_dialog"):
                window._on_worker_success("serif_qc", qc_result)
            self.assertIn("serif", window._qc_cache)
            self.assertEqual(window.qc_rows[0]["entry_kind"], "SYNTHETIC_PROBE")
            self.assertEqual(window.qc_preview_layout.direction().name, "TopToBottom")
            self.assertFalse(window.qc_jp_slot.isVisible())
            self.assertFalse(window.qc_official_slot.isVisible())
            self.assertTrue(window.qc_candidate_slot.isVisible())
            self.assertTrue(window.btn_qc_open_sheets.isEnabled())
            window.qc_rows = []
            window.qc_table.setRowCount(0)

            # Execute synchronous Serif run and populate GUI table + preview
            serif_mod = window.registry.get("serif")
            serif_res = serif_mod.run(window.config, render_drafts=True, allow_network=False)
            window.decisions = serif_res.decisions
            window._update_badges_and_table()
            self.assertEqual(window.table.rowCount(), 1)
            self.assertEqual(window.table.horizontalHeaderItem(5).text(), "EN Size")
            self.assertTrue(window.name_tabs.isTabVisible(1))
            window.table.selectRow(0)
            app.processEvents()
            self.assertTrue(window.btn_add_override.isEnabled())

            # Every reviewed official Serif transform can be approved into Re_Fit/.
            from types import SimpleNamespace
            from unittest.mock import patch

            staged_preview = self.root / "serif-reviewed.png"
            root_manual = alpha / "Serif" / "chara_serif_105801.png"
            write_solid_rgba_png(staged_preview, 256, 64, (255, 102, 120, 255))
            write_solid_rgba_png(root_manual, 256, 64, (255, 102, 120, 255))
            for action in ("SQUEEZE", "WIDTH_SQUEEZE", "TWO_LINE_UNWRAPPED", "EDGE_CLEANED"):
                decision = SimpleNamespace(
                    jp_path=staged_preview,
                    output_path=staged_preview,
                    source_en_path=root_manual,
                    en_source_label="Patch — Root Manual (Alpha/Serif/)",
                    dimension_action=action,
                    draft_rendered=False,
                    bucket="SPECIAL_STYLE_REVIEW",
                    active_en_path=None,
                    scale_x=0.25,
                    padded=False,
                    target_style="PINK",
                    unit_id=105801,
                    texture_id=1058,
                    variant="base",
                    variant_label="Base",
                    unit_name="Test Character",
                    unit_name_jp="テスト",
                    jp_dimensions="256x64",
                    reason="Reviewed Serif transform",
                    mapping_status="MAPPED",
                    padding_offset="",
                )
                with patch.object(window, "_selected_decision", return_value=decision):
                    window._on_row_selected()
                    self.assertTrue(window.btn_approve_one.isEnabled(), action)
                    self.assertEqual(window.btn_approve_one.text(), "Approve → Re_Fit/")

            # 4-slot Serif preview shows Global Datamine, Existing, and Product while blocking overwrite
            from quria.core.plugin import BUCKET_EXACT_MATCH, TriageDecision

            crunchy_ref = self.root / "crunchy-ref.png"
            installed_global = alpha / "Serif/Global/Pecorine/chara_serif_105801.png"
            write_solid_rgba_png(crunchy_ref, 256, 64, (255, 102, 120, 255))
            write_solid_rgba_png(installed_global, 512, 64, (255, 102, 120, 255))
            four_slot_dec = TriageDecision(
                texture_id=1058,
                unit_id=105801,
                variant="base",
                variant_label="Gacha Get",
                filename="chara_serif_105801.png",
                jp_path=staged_preview,
                jp_dimensions="512x64",
                jp_palette="PINK",
                jp_sha256="0" * 64,
                unit_name="Pecorine",
                unit_name_jp="ペコリーヌ",
                base_character="Pecorine",
                folder_name="Pecorine",
                rarity=3,
                target_style="PINK",
                mapping_status="MAPPED",
                profile_status="MAPPED",
                bucket=BUCKET_EXACT_MATCH,
                reason="PAD from Crunchyroll/chara_serif_105801.png.",
                source_en_path=crunchy_ref,
                output_path=staged_preview,
                padded=True,
                padding_offset="128,0",
                active_en_path=installed_global,
                active_en_label="Patch — Global/ (Installed)",
                active_en_dimensions="512x64",
                reference_path=crunchy_ref,
                reference_origin="REPO_GLOBAL_FALLBACK",
                reference_label="Patch — Crunchyroll/ (Legacy Fallback)",
                reference_dimensions="256x64",
                en_dimensions="256x64",
                dimension_action="PAD",
                en_source_label="Patch — Crunchyroll/ (Legacy Fallback)",
                problem="LOSSLESS_PAD",
            )
            window.decisions = [four_slot_dec]
            window._update_badges_and_table()
            self.assertEqual(window.badge_buttons["EXISTING"].text(), "Existing (1)")
            window.table.selectRow(0)
            app.processEvents()
            self.assertFalse(window.ref_preview_slot.isHidden())
            self.assertFalse(window.existing_preview_slot.isHidden())
            self.assertFalse(window.en_preview_slot.isHidden())
            self.assertFalse(window.btn_approve_one.isEnabled())
            self.assertEqual(window.btn_approve_one.text(), "Already installed (review only)")

            # Switch back to Name mode and confirm Name work_dir stayed isolated
            window._switch_mode("name")
            self.assertTrue(window.name_tabs.isTabVisible(1))
            self.assertEqual(window.row_jp_dir.local_value(), str(cdn_root))
            self.assertEqual(window.row_en_dir.local_value(), str(repo_root))
            self.assertIn(str(alpha / "Name"), window.resolved_paths_lbl.text())

            # Global root activates audit automatically, even if the original folder is empty.
            global_root = self.root / "global/unit"
            global_root.mkdir(parents=True)
            window.row_global_datamine.set_values(str(global_root))
            window.refresh_preflight()
            window._refresh_cli_strip()
            self.assertTrue(window.config.reference_audit)
            self.assertIn("fallback", window.reference_status_lbl.text())
            self.assertIn("--global-datamine-root", window.cli_strip.text())
            self.assertIn("--reference-mode", window.cli_strip.text())
            window.reference_mode_combo.setCurrentIndex(window.reference_mode_combo.findData("incremental"))
            self.assertFalse(window.config.reference_audit)

            name_mod = window.registry.get("name")
            run_res = name_mod.run(window.config, apply_stage=True, recolor=True, render_drafts=True, allow_network=False)
            window.decisions = run_res.decisions
            window._update_badges_and_table()
            self.assertGreater(window.table.rowCount(), 10)
            window.table.selectRow(0)
            app.processEvents()
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
