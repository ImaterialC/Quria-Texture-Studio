"""Offline tests for Base64 portable HTML gallery integrity, contact sheets, and CLI workflows."""

from __future__ import annotations

import base64
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fixtures import populate_sample_workspace
from quria.cli.main import build_cli_command, main as cli_main
from quria.core.config import save_config
from quria.core.recolor import PIL_AVAILABLE


class TestGalleryAndCLI(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_build_cli_command_serif_qc_flags_and_independent_font(self) -> None:
        cfg = populate_sample_workspace(self.root)
        cfg.active_module = "serif"
        cfg.config_path = self.root / "config.json"
        cfg.sources.serif_font_path = str(self.root / "serif-bold.ttf")
        cfg.sources.serif_qc_samples = str(self.root / "serif-samples.json")
        save_config(cfg, cfg.config_path)

        cmd = build_cli_command(
            cfg, subcommand="qc", qc_ids="114301,114301_04",
            qc_samples=str(self.root / "override-samples.json"), embed_images=True,
        )
        for flag in (
            "quria qc", "--module serif", "--ids 114301,114301_04", "--serif-font",
            "--qc-samples", "--embed-images",
        ):
            self.assertIn(flag, cmd)
        self.assertIn(str(self.root / "serif-bold.ttf"), cmd)
        self.assertIn(str(self.root / "override-samples.json"), cmd)
        relative = build_cli_command(cfg, subcommand="qc", qc_ids="114301", embed_images=False)
        self.assertIn("--no-embed-images", relative)
        self.assertNotIn("--embed-images", relative)

    def test_cli_run_and_qc_survive_strict_cp932_streams(self) -> None:
        class StrictCp932:
            encoding = "cp932"

            def __init__(self) -> None:
                self.parts: list[str] = []

            def write(self, value: str) -> int:
                value.encode(self.encoding, errors="strict")
                self.parts.append(value)
                return len(value)

            def flush(self) -> None:
                return None

        cfg = populate_sample_workspace(self.root)
        cfg.active_module = "serif"
        cfg.sources.jp_textures.local_path = str(self.root / "jp_datamine")
        serif_jp = Path(cfg.sources.jp_textures.local_path) / "chara_serif_114301.png"
        from fixtures import write_solid_rgba_png
        write_solid_rgba_png(serif_jp, 512, 64, (255, 100, 150, 255))
        from quria.modules.serif.layout import resolve_serif_font
        font = resolve_serif_font()
        if font is None:
            self.skipTest("No compatible Serif font installed")
        cfg.sources.serif_font_path = str(font)
        dictionary = self.root / "serif-dictionary.json"
        dictionary.write_text('{"114301":{"en":"A short test phrase","jp":"試験"}}', encoding="utf-8")
        cfg.sources.serif_dictionary.local_path = str(dictionary)
        config_path = self.root / "日本語-config.json"
        save_config(cfg, config_path)

        for args in (
            ["run", "--config", str(config_path), "--module", "serif", "--render-drafts", "--offline"],
            ["qc", "--config", str(config_path), "--module", "serif", "--ids", "sample_512_short", "--offline"],
        ):
            stdout, stderr = StrictCp932(), StrictCp932()
            with patch("sys.stdout", stdout), patch("sys.stderr", stderr):
                code = cli_main(args)
            self.assertIn(code, (0, 2), "CLI returned an unexpected failure")
            self.assertNotIn("UnicodeEncodeError", "".join(stdout.parts + stderr.parts))

    def test_cli_init_config_and_preflight_missing_folder(self) -> None:
        cfg_file = self.root / "starter/config.json"
        rc = cli_main(["init-config", "--output", str(cfg_file)])
        self.assertEqual(rc, 0)
        self.assertTrue(cfg_file.is_file())
        self.assertTrue((self.root / "starter/name_overrides.json").is_file())

        # Running with unconfigured/missing folders returns non-zero preflight cleanly without crashing
        rc_fail = cli_main(["run", "--config", str(cfg_file), "--offline"])
        self.assertEqual(rc_fail, 2)

    @unittest.skipUnless(PIL_AVAILABLE, "Pillow is not installed")
    def test_portable_base64_html_survives_moving_and_deleting_png_folders(self) -> None:
        cfg = populate_sample_workspace(self.root, raw_jp_db=True, include_unmapped_jp_png=True)
        cfg_path = self.root / "config.json"
        save_config(cfg, cfg_path)

        # 1. Run via CLI
        rc = cli_main(
            ["run", "--config", str(cfg_path), "--apply", "--recolor", "--render-drafts", "--embed-images", "--offline"]
        )
        self.assertEqual(rc, 0)

        # 2. Validate via CLI
        rc_val = cli_main(["validate", "--config", str(cfg_path), "--no-git-check", "--offline"])
        self.assertEqual(rc_val, 0)

        # 3. Export portable Base64 HTML + contact sheets via CLI
        portable_html = self.root / "exported_standalone_gallery.html"
        rc_prev = cli_main(
            ["preview", "--config", str(cfg_path), "--embed-images", "--output-html", str(portable_html), "--offline"]
        )
        self.assertEqual(rc_prev, 0)
        self.assertTrue(portable_html.is_file())

        # Verify PNG contact sheets built
        previews_dir = cfg.work_path / "reports/previews"
        self.assertTrue((previews_dir / "recolor_review_sheet_001.png").is_file())
        self.assertTrue((previews_dir / "draft_rendered_sheet_001.png").is_file())

        # 4. Also verify lightweight relative-path HTML rebuild works
        light_html = cfg.work_path / "reports/gallery_light.html"
        rc_light = cli_main(
            ["preview", "--config", str(cfg_path), "--no-embed-images", "--output-html", str(light_html), "--offline"]
        )
        self.assertEqual(rc_light, 0)
        self.assertTrue((cfg.work_path / "reports/jp_ref/chara_name_1100.png").is_file())
        self.assertIn("jp_ref/chara_name_1100.png", light_html.read_text(encoding="utf-8"))

        # 5. Delete ALL original JP, EN, and work folders to prove Base64 HTML is 100% unbreakable!
        shutil.rmtree(self.root / "jp_datamine")
        shutil.rmtree(self.root / "en_textures")
        shutil.rmtree(self.root / "_work")

        html_content = portable_html.read_text(encoding="utf-8")
        self.assertIn("Quria: PriconneRe:TL Texture Studio — by Cornelia", html_content)
        img_srcs = re.findall(r'<img src="([^"]+)"', html_content)
        self.assertGreater(len(img_srcs), 20)
        for src in img_srcs:
            self.assertTrue(src.startswith("data:image/png;base64,"), f"Non-embedded img src found: {src[:60]}")
            raw_bytes = base64.b64decode(src.split(",", 1)[1])
            self.assertEqual(raw_bytes[:8], b"\x89PNG\r\n\x1a\n")


if __name__ == "__main__":
    unittest.main()
