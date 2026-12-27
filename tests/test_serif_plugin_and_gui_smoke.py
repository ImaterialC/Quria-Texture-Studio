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

            # A preview drag back into the workspace finds the exact variant behind filters.
            from PySide6.QtCore import QPointF, Qt
            from PySide6.QtGui import QDropEvent
            from quria.gui.widgets import file_menu

            dec = window.decisions[0]
            self.assertEqual(window.preview_jp._path, dec.jp_path)
            mime = window.preview_jp._drag_mime()
            self.assertEqual(Path(mime.urls()[0].toLocalFile()), dec.jp_path.resolve())
            menu = file_menu(window, [("", dec.jp_path)], preview=True)
            actions = [a.text() for a in menu.actions() if not a.isSeparator()]
            self.assertEqual(actions, ["Show Location", "Copy Image Path"])
            window.search_input.setText("no-match")
            window._set_bucket_filter("PADDED")
            self.assertIsNone(window.preview_jp._path)
            drop = QDropEvent(
                QPointF(), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
            )
            window.dropEvent(drop)
            self.assertTrue(drop.isAccepted())
            self.assertIs(window._selected_decision(), dec)
            self.assertEqual(window.name_tabs.currentIndex(), 0)
            self.assertEqual(window.preview_jp._path, dec.jp_path)
            with (
                patch.object(dec, "mapping_status", "NO_METADATA"),
                patch("quria.gui.main_window.QMessageBox.information") as notice,
                patch("quria.gui.main_window.SerifOverrideDialog") as dialog,
            ):
                window.btn_add_override.click()
                dialog.assert_not_called()
                self.assertIn("Run Pipeline", notice.call_args.args[2])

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

    @unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is not installed in this interpreter")
    def test_picker_drop_discovery_and_db_switch(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from unittest.mock import patch
        from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
        from PySide6.QtGui import QDropEvent
        from PySide6.QtWidgets import QApplication
        from quria.core.config import load_config
        from quria.core.jp_check import JPCheck
        from quria.gui.main_window import QuriaMainWindow

        app = QApplication.instance() or QApplication([])
        cfg = populate_sample_workspace(self.root, raw_jp_db=True)
        cfg_path = save_config(cfg, self.root / "config.json")
        window = QuriaMainWindow(cfg_path)
        self.addCleanup(window.close)
        db = Path(cfg.sources.master_db.local_path)
        (db.parent / "kyouka_asset_explorer.py").touch()
        other = db.with_name("other.db")
        other.write_bytes(db.read_bytes())

        def drop(row, path):
            mime = QMimeData()
            mime.setUrls([QUrl.fromLocalFile(str(path))])
            event = QDropEvent(
                QPointF(), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
            )
            row.dropEvent(event)
            return event.isAccepted()

        self.assertFalse(drop(window.row_master_db, db.parent))
        self.assertFalse(drop(window.kyouka_settings.root, db))
        self.assertTrue(drop(window.row_master_db, other))
        self.assertEqual(window.btn_save_cfg.text(), "Save config.json *")
        self.assertTrue(drop(window.row_master_db, db))
        self.assertEqual(window.btn_save_cfg.text(), "Save config.json")
        self.assertFalse(window.jp_bar.use_detected.isHidden())
        self.assertFalse(window.config.kyouka_sync.root)
        window.jp_bar.use_detected.click()
        self.assertEqual(window.config.kyouka_sync.root, str(db.parent))
        self.assertTrue(window.jp_bar.use_detected.isHidden())
        window.jp_bar.present(JPCheck(kyouka_db_path=str(other)))
        self.assertFalse(window.jp_bar.switch_db.isHidden())
        with patch.object(window, "_check_jp") as check:
            window.jp_bar.switch_db.click()
            check.assert_called_once_with()
        self.assertEqual(load_config(cfg_path).sources.master_db.local_path, str(other))
        self.assertEqual(window.btn_save_cfg.text(), "Save config.json")
        self.assertTrue(window.jp_bar.switch_db.isHidden())
        self.assertTrue(drop(window.kyouka_settings.root, self.root / "jp_datamine"))
        self.assertEqual(window.btn_save_cfg.text(), "Save config.json *")

    @unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is not installed in this interpreter")
    def test_jp_sync_gui_lifecycle_and_recovery(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import threading
        import time
        from unittest.mock import patch

        from PySide6.QtWidgets import QApplication
        from quria.core.jp_check import JPCheck
        from quria.core.jp_sync import JPSync
        from quria.gui.main_window import QuriaMainWindow

        cfg = populate_sample_workspace(self.root, raw_jp_db=True)
        cfg.kyouka_sync.root = str(self.root / "kyouka")
        cfg_path = self.root / "config.json"
        save_config(cfg, cfg_path)

        app = QApplication.instance() or QApplication([])

        def wait_for(cond, timeout=5.0):
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                app.processEvents()
                if cond():
                    return
                time.sleep(0.01)
            raise TimeoutError("Timed out waiting for GUI state")

        # 1. Delayed startup check + A->B->A snapshot invalidation + double-click guard
        gate = threading.Event()
        calls = 0

        def delayed_check(_cfg):
            nonlocal calls
            calls += 1
            gate.wait(timeout=2.0)
            return JPCheck(db_status="offline_fallback", warnings=["offline"])

        window = QuriaMainWindow(config_path=cfg_path)
        try:
            with patch.object(window._jp_checker, "check", side_effect=delayed_check):
                window.show()
                wait_for(lambda: window._jp_check_worker is not None)
                self.assertTrue(window.btn_run.isEnabled())
                self.assertFalse(window.jp_bar.isEnabled())
                window._check_jp()  # double-click guard while check active
                self.assertEqual(calls, 1)

                # A -> B -> A edit invalidates snapshot so stale delayed result is discarded
                orig_root = window.kyouka_settings.root.local_value()
                window.kyouka_settings.root.local_edit.setText(orig_root + "_b")
                window.kyouka_settings.root.local_edit.setText(orig_root)
                gate.set()
                wait_for(lambda: window._jp_check_worker is None)
                self.assertIsNone(window.jp_bar.report)
                self.assertIn("unchecked", window.jp_bar.status.text().lower())

                # Run offline check cleanly without stale edit
                window._check_jp()
                wait_for(lambda: window._jp_check_worker is None)
                self.assertIsNotNone(window.jp_bar.report)
                self.assertEqual(window.jp_bar.report.db_status, "offline_fallback")
                self.assertTrue(window.btn_run.isEnabled())

            # 2. Launcher save/reload round-trip
            window.kyouka_settings.root.set_values(str(self.root / "kyouka2"))
            window.kyouka_settings.python.set_values("python3")
            window.kyouka_settings.args.setPlainText("-3.12\n-u")
            window._sync_config_from_fields()
            save_config(window.config, cfg_path)
        finally:
            gate.set()
            window.close()

        reloaded = QuriaMainWindow(config_path=cfg_path)
        try:
            self.assertEqual(reloaded.kyouka_settings.root.local_value(), str(self.root / "kyouka2"))
            self.assertEqual(reloaded.kyouka_settings.python.local_value(), "python3")
            self.assertEqual(reloaded.config.kyouka_sync.python_args, ["-3.12", "-u"])

            # 3. Blocked DB reads during sync + double-click guard + recovery across outcomes
            sync_gate = threading.Event()
            sync_calls = 0

            def gated_sync(*_a, **_kw):
                nonlocal sync_calls
                sync_calls += 1
                sync_gate.wait(timeout=2.0)
                return JPSync(status="ok", db_status="up_to_date", active_version="100", remote_version="100")

            reloaded.jp_bar.present(JPCheck(db_status="update_available", active_version="99", remote_version="100"))
            with patch("quria.gui.main_window.sync_jp", side_effect=gated_sync):
                reloaded.jp_bar.update_sources.click()
                wait_for(lambda: reloaded._worker is not None)
                self.assertTrue(reloaded._syncing_jp)
                self.assertFalse(reloaded.centralWidget().isEnabled())
                reloaded._update_jp()  # double-click guard
                reloaded._run_pipeline_async()  # blocked during sync
                reloaded._generate_qc_async()  # blocked during sync
                reloaded._run_export_html_async(True)  # blocked during sync
                self.assertEqual(sync_calls, 1)
                sync_gate.set()
                wait_for(lambda: reloaded._worker is None)
                self.assertTrue(reloaded.centralWidget().isEnabled())
                self.assertTrue(reloaded.btn_run.isEnabled())

            for outcome in (
                JPSync(status="partial", failed={"b.unity3d": "timeout"}),
                JPSync(status="error", warnings=["bad db"]),
                JPSync(status="cancelled"),
            ):
                reloaded.jp_bar.present(JPCheck(db_status="update_available"))
                with patch("quria.gui.main_window.sync_jp", return_value=outcome):
                    reloaded.jp_bar.update_sources.click()
                    wait_for(lambda: reloaded._worker is None)
                self.assertTrue(reloaded.centralWidget().isEnabled())
                self.assertTrue(reloaded.btn_run.isEnabled())
                self.assertFalse(reloaded.btn_open_name_html.isEnabled())

            reloaded.jp_bar.present(JPCheck(db_status="update_available"))
            with patch("quria.gui.main_window.sync_jp", side_effect=RuntimeError("boom")):
                reloaded.jp_bar.update_sources.click()
                wait_for(lambda: reloaded._worker is None)
            self.assertTrue(reloaded.centralWidget().isEnabled())
            self.assertTrue(reloaded.btn_run.isEnabled())
            self.assertIn("boom", reloaded.jp_bar.status.toolTip() + reloaded.jp_bar.status.text())

            # 4. Window close waits for active worker
            close_gate = threading.Event()
            with patch("quria.gui.main_window.sync_jp", side_effect=lambda *_a, **_kw: (close_gate.wait(2.0), JPSync(status="ok"))[1]):
                reloaded.jp_bar.present(JPCheck(db_status="update_available"))
                reloaded.jp_bar.update_sources.click()
                wait_for(lambda: reloaded._worker is not None)
                reloaded.close()
                self.assertTrue(reloaded._closing)
                self.assertFalse(reloaded.centralWidget().isEnabled())
                self.assertIn("Closing", reloaded.jp_bar.status.text())
                close_gate.set()
                wait_for(lambda: reloaded._worker is None and not reloaded.isVisible())
        finally:
            reloaded.close()


if __name__ == "__main__":
    unittest.main()
