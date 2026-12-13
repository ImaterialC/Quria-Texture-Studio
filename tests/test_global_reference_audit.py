"""Regression coverage for external originals, fallback and reference-first triage."""

from __future__ import annotations

import csv
import shutil
import tempfile
import unittest
from pathlib import Path

from fixtures import populate_sample_workspace, write_solid_rgba_png
from quria.core.config import load_config, save_config
from quria.core.guards import ProtectedPathError, sha256_file, snapshot_directory_hashes
from quria.core.plugin import (
    BUCKET_EXACT_MATCH, BUCKET_EXISTING, BUCKET_MISSING_MASTER,
    BUCKET_NEEDS_RECOLOR, BUCKET_SPECIAL_STYLE,
)
from quria.modules.name.module import NameTextureModule
from quria.modules.name.qc import build_name_qc


class TestGlobalReferenceAudit(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.config = populate_sample_workspace(self.root)
        self.module = NameTextureModule()
        self.en = self.config.active_en_path_for("name")
        self.original_root = self.root / "[Gacha]" / "PSD/Priconne/en_texture/unit"
        self.originals = self.original_root / "name"
        self.originals.mkdir(parents=True)
        self.config.sources.global_datamine_root = str(self.original_root)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _populate_originals(self):
        for folder, tid in (("Pecorine", 1058), ("Akari", 1006)):
            shutil.copy2(self.en / f"Global/{folder}/chara_name_{tid}.png",
                         self.originals / f"chara_name_{tid}.png")

    def test_external_originals_reclassify_installed_assets_without_modification(self):
        self._populate_originals()
        dirty = self.en / "Global/Pecorine/chara_name_1058.png"
        write_solid_rgba_png(dirty, 256, 128, (17, 255, 23, 255))
        write_solid_rgba_png(self.en / "Re_Color/Akari/chara_name_1152.png", 256, 128, (0, 0, 0, 255))
        write_solid_rgba_png(self.en / "Re_Image/Lyrael/chara_name_1401.png", 256, 128, (0, 0, 0, 255))
        en_before = snapshot_directory_hashes(self.en)
        ref_before = snapshot_directory_hashes(self.original_root)
        self.assertTrue(self.config.reference_audit)
        result = self.module.run(self.config, apply_stage=True, recolor=True,
                                 render_drafts=True, allow_network=False)
        decisions = {d.texture_id: d for d in result.decisions}
        self.assertEqual(decisions[1058].bucket, BUCKET_EXACT_MATCH)
        self.assertEqual(decisions[1058].source_en_path, self.originals / "chara_name_1058.png")
        self.assertEqual(decisions[1058].active_en_path, dirty)
        self.assertEqual(sha256_file(decisions[1058].output_path),
                         sha256_file(self.originals / "chara_name_1058.png"))
        self.assertNotEqual(sha256_file(dirty), sha256_file(decisions[1058].output_path))
        self.assertEqual(decisions[1152].bucket, BUCKET_NEEDS_RECOLOR)
        self.assertEqual(decisions[1401].bucket, BUCKET_MISSING_MASTER)
        self.assertIsNotNone(decisions[1401].active_en_path)
        # Repository Global contains Maho, but external reference has no Maho.
        self.assertEqual(decisions[1010].bucket, BUCKET_MISSING_MASTER)
        self.assertEqual(decisions[1185].bucket, BUCKET_SPECIAL_STYLE)
        self.assertIsNone(decisions[1185].output_path)
        self.assertFalse(decisions[1185].draft_rendered)
        self.assertIn("NONE", decisions[1185].reason)
        self.assertNotIn(BUCKET_EXISTING, {d.bucket for d in decisions.values()})
        self.assertEqual(snapshot_directory_hashes(self.en), en_before)
        self.assertEqual(snapshot_directory_hashes(self.original_root), ref_before)
        with result.reports["manifest"].open(encoding="utf-8-sig", newline="") as stream:
            rows = {int(row["texture_id"]): row for row in csv.DictReader(stream)}
        self.assertEqual(rows[1058]["reference_origin"], "EXTERNAL_GLOBAL")
        self.assertEqual(rows[1058]["active_en_path"], str(dirty))
        self.module.validate(self.config, check_git_clean=False, allow_network=False)
        with self.assertRaises(ProtectedPathError):
            self.module.approve_single(self.config, decisions[1058])
        proposed = self.module.promote(self.config, apply_changes=False, fan_out=False, allow_network=False)
        self.assertTrue(any("already exists" in reason for _, reason in proposed.skipped))
        self.assertEqual(snapshot_directory_hashes(self.en), en_before)
        self.assertEqual(snapshot_directory_hashes(self.original_root), ref_before)

    def test_empty_original_folder_uses_repository_global_only(self):
        self.assertTrue(self.config.reference_audit)
        preflight = {item.key: item for item in self.module.preflight(self.config).items}
        self.assertEqual(preflight["global_datamine_root"].status, "WARNING")
        result = self.module.run(self.config, allow_network=False)
        decisions = {d.texture_id: d for d in result.decisions}
        self.assertEqual(decisions[1058].bucket, BUCKET_EXACT_MATCH)
        self.assertEqual(decisions[1058].reference_origin, "REPO_GLOBAL_FALLBACK")
        self.assertEqual(decisions[1058].source_en_path,
                         self.en / "Global/Pecorine/chara_name_1058.png")
        # A Manual asset is installed, not an original master.
        self.assertEqual(decisions[1409].bucket, BUCKET_MISSING_MASTER)
        self.assertIsNotNone(decisions[1409].active_en_path)
        self.config.options.reference_mode = "incremental"
        result = self.module.run(self.config, allow_network=False)
        self.assertEqual({d.texture_id: d.bucket for d in result.decisions}[1058], BUCKET_EXISTING)

    def test_qc_uses_same_external_originals_and_config_round_trip(self):
        self._populate_originals()
        cfg_path = self.root / "config.json"
        save_config(self.config, cfg_path)
        self.config = load_config(cfg_path)
        self.assertEqual(self.config.global_name_reference_path, self.originals)
        resolved = self.module._resolve_inputs(self.config, allow_network=False, require_jp=False)
        result = build_name_qc(self.config, resolved, texture_ids={1058, 1010})
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["reference_origin"], "EXTERNAL_GLOBAL")
        self.assertEqual(result["rows"][0]["reference_path"],
                         str(self.originals / "chara_name_1058.png"))
        self.assertIn("Original Global datamine", result["gallery"].read_text(encoding="utf-8"))

    def test_original_folder_and_staging_cannot_overlap(self):
        self.config.outputs.work_dir = str(self.originals / "work")
        with self.assertRaises(ProtectedPathError):
            self.module._resolve_inputs(self.config, allow_network=False)
        self.assertFalse((self.originals / "work").exists())
