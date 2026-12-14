"""Shared-root path routing regressions with offline miniature repository trees."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from fixtures import populate_sample_workspace, write_solid_rgba_png
from quria.core.config import load_config, save_config
from quria.core.module_paths import ALPHA_PARTS
from quria.modules import NameTextureModule, SerifTextureModule
from quria.modules.name.qc import build_name_qc


class TestSharedModuleRoots(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cfg = populate_sample_workspace(self.root)
        self.cdn = self.root / "CDN"
        self.name_jp = self.cdn / "a/unit/name"
        self.serif_jp = self.cdn / "a/unit/serif"
        self.name_jp.parent.mkdir(parents=True)
        Path(self.cfg.sources.jp_textures.local_path).rename(self.name_jp)
        write_solid_rgba_png(self.serif_jp / "chara_serif_105801_01.png", 256, 64, (255, 0, 0, 255))
        self.repo = self.root / "PriconneRe-TL"
        self.alpha = self.repo.joinpath(*ALPHA_PARTS)
        self.alpha.mkdir(parents=True)
        self.name_en = self.alpha / "Name"
        self.serif_en = self.alpha / "Serif"
        Path(self.cfg.outputs.active_en_dir).rename(self.name_en)
        self.serif_en.mkdir()
        self.cfg.sources.jp_textures.local_path = str(self.cdn)
        self.cfg.outputs.active_en_dir = str(self.repo)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_mode_switch_routes_both_roots_without_mutating_settings(self) -> None:
        for mode, jp, en, work in (
            ("name", self.name_jp, self.name_en, "quria_name"),
            ("serif", self.serif_jp, self.serif_en, "quria_serif"),
            ("name", self.name_jp, self.name_en, "quria_name"),
        ):
            self.cfg.active_module = mode
            self.assertEqual(self.cfg.jp_source_for(mode).resolved_local_path(self.cfg.base_dir), jp)
            self.assertEqual(self.cfg.active_en_path, en)
            self.assertEqual(self.cfg.work_path.name, work)
            module = NameTextureModule() if mode == "name" else SerifTextureModule()
            self.assertTrue(module.preflight(self.cfg).ok)
            self.assertEqual(self.cfg.sources.jp_textures.local_path, str(self.cdn))
            self.assertEqual(self.cfg.outputs.active_en_dir, str(self.repo))

    def test_old_module_and_provenance_paths_migrate_when_loading(self) -> None:
        self.cfg.sources.jp_textures.local_path = str(self.serif_jp)
        self.cfg.outputs.active_en_dir = str(self.serif_en / "Crunchyroll")
        config_file = self.root / "config.json"
        config_file.write_text(json.dumps(self.cfg.to_dict()), encoding="utf-8")
        loaded = load_config(config_file)
        self.assertEqual(loaded.sources.jp_textures.local_path, str(self.cdn))
        self.assertEqual(loaded.outputs.active_en_dir, str(self.repo))
        self.assertEqual(loaded.active_en_path_for("name"), self.name_en)
        self.assertEqual(loaded.active_en_path_for("serif"), self.serif_en)
        self.assertEqual(json.loads(config_file.read_text())["outputs"]["active_en_dir"],
                         str(self.serif_en / "Crunchyroll"))
        save_config(loaded, config_file)
        self.assertEqual(load_config(config_file).outputs.active_en_dir, str(self.repo))

    def test_name_run_and_qc_use_canonical_subtrees_not_other_modules(self) -> None:
        # A duplicate name ID elsewhere under CDN must not pollute the canonical Name scan.
        write_solid_rgba_png(self.cdn / "unrelated/chara_name_1058.png", 256, 128, (0, 0, 0, 255))
        module = NameTextureModule()
        resolved = module._resolve_inputs(self.cfg, allow_network=False)
        self.assertEqual(resolved["jp_dir"], self.name_jp)
        result = module.run(self.cfg, allow_network=False)
        self.assertGreater(len(result.decisions), 0)
        self.assertTrue(all(d.jp_path.parent == self.name_jp for d in result.decisions))
        qc = build_name_qc(self.cfg, resolved, texture_ids={1058})
        self.assertEqual(qc["rendered"], 1)
        self.assertTrue(Path(qc["rows"][0]["reference_path"]).is_relative_to(self.name_en))
        self.assertTrue(Path(qc["gallery"]).is_relative_to(self.cfg.work_path_for("name")))

    def test_missing_module_does_not_fall_back_to_other_module(self) -> None:
        self.serif_jp.rename(self.serif_jp.with_name("old_serif"))
        self.serif_en.rmdir()
        self.cfg.active_module = "serif"
        self.assertFalse(SerifTextureModule().preflight(self.cfg).ok)
        self.assertEqual(self.cfg.active_en_path, self.serif_en)
        self.assertEqual(self.cfg.jp_source_for("serif").resolved_local_path(self.cfg.base_dir), self.serif_jp)
        self.assertNotEqual(self.cfg.work_path, self.cfg.work_path_for("name"))
