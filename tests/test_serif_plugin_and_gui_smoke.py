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

        # Stage synthetic Serif JP & EN folders alongside Name workspace to test switching into active Serif mode
        jp_serif_sub = Path(cfg.sources.jp_textures.local_path) / "a/unit/serif"
        en_serif_dir = self.root / "en_textures/Serif"
        pink = (255, 118, 134, 255)
        write_solid_rgba_png(jp_serif_sub / "chara_serif_105801.png", 512, 64, pink)
        write_solid_rgba_png(jp_serif_sub / "chara_serif_105801_03.png", 1024, 32, pink)
        write_solid_rgba_png(jp_serif_sub / "chara_serif_105801_04.png", 512, 64, pink)
        write_solid_rgba_png(en_serif_dir / "Crunchyroll/chara_serif_105801.png", 512, 32, pink)

        serif_ovr = self.root / "serif_overrides.json"
        add_serif_override(serif_ovr, 105801, "03", "Crazy stuff! Time to power up!")
        cfg.sources.serif_overrides = str(serif_ovr)
        cfg.outputs.serif_active_en_dir = str(en_serif_dir)
        cfg.outputs.serif_work_dir = str(self.root / "_work/quria_serif")

        cfg_path = self.root / "config.json"
        save_config(cfg, cfg_path)

        app = QApplication.instance() or QApplication([])
        window = QuriaMainWindow(config_path=cfg_path)
        try:
            self.assertIn("Quria: PriconneRe:TL Texture Studio — by Cornelia", window.windowTitle())
            self.assertIn("Ready", window.preflight_pill.text())
            self.assertIn("quria run", window.cli_strip.text())
            self.assertIn("--embed-images", window.cli_strip.text())

            # Switch Mode Switcher to active Serif workspace
            window._switch_mode("serif")
            self.assertEqual(window.active_module_id, "serif")
            self.assertIn("--module serif", window.cli_strip.text())
            self.assertIn("quria_serif", window.row_work_dir.local_value())
            self.assertEqual(window.table.horizontalHeaderItem(1).text(), "Variant")

            # Execute synchronous Serif run and populate GUI table + preview
            serif_mod = window.registry.get("serif")
            serif_res = serif_mod.run(window.config, render_drafts=True, allow_network=False)
            window.decisions = serif_res.decisions
            window._update_badges_and_table()
            self.assertEqual(window.table.rowCount(), 3)
            window.table.selectRow(1)
            app.processEvents()
            self.assertTrue(window.btn_add_override.isEnabled())

            # Switch back to Name mode and confirm Name work_dir stayed isolated
            window._switch_mode("name")
            self.assertEqual(window.active_module_id, "name")
            self.assertIn("quria_name", window.row_work_dir.local_value())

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
