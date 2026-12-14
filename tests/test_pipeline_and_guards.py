"""Offline tests for pure 4-folder provenance, Global/Manual guards, promotion, and QA validator."""

from __future__ import annotations

import csv
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fixtures import populate_sample_workspace, write_solid_rgba_png
from quria.core.guards import ProtectedFolderGuard, ProtectedPathError, sha256_file
from quria.core.plugin import (
    BUCKET_EXACT_MATCH,
    BUCKET_EXISTING,
    BUCKET_MISSING_MASTER,
    BUCKET_NEEDS_RECOLOR,
    BUCKET_SPECIAL_STYLE,
)
from quria.core.recolor import PIL_AVAILABLE
from quria.core.validator import verify_va_parity
from quria.modules.name.module import NameTextureModule


class TestPipelineAndGuards(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_protected_folder_guard_enforces_global_and_manual_policies(self) -> None:
        cfg = populate_sample_workspace(self.root, raw_jp_db=False)
        en_root = cfg.active_en_path
        assert en_root is not None
        guard = ProtectedFolderGuard(en_root, global_subdir="Global", manual_subdir="Manual")

        # Manual is strictly forbidden in ALL modes
        with self.assertRaises(ProtectedPathError):
            guard.assert_run_writable(en_root / "Manual/new.png")
        with self.assertRaises(ProtectedPathError):
            guard.assert_promote_writable(en_root / "Manual/new.png", allow_global_add_only=True)
        with self.assertRaises(ProtectedPathError):
            guard.assert_deletable(en_root / "Manual/chara_name_1409.png")

        # Global is strictly read-only during run
        with self.assertRaises(ProtectedPathError):
            guard.assert_run_writable(en_root / "Global/Pecorine/chara_name_1100.png")

        # Global is strict add-only during promote: existing files refuse overwrite, new files allowed
        with self.assertRaises(ProtectedPathError):
            guard.assert_promote_writable(
                en_root / "Global/Pecorine/chara_name_1058.png", allow_global_add_only=True
            )
        guard.assert_promote_writable(
            en_root / "Global/Pecorine/chara_name_1100.png", allow_global_add_only=True
        )
        # Re_Color and Re_Image are writable during promote
        guard.assert_promote_writable(en_root / "Re_Color/Akari/chara_name_1152.png")
        guard.assert_promote_writable(en_root / "Re_Image/Lyrael/chara_name_1401.png")

    @unittest.skipUnless(PIL_AVAILABLE, "Pillow is not installed")
    def test_run_stages_exact_match_without_touching_active_provenance_folders(self) -> None:
        cfg = populate_sample_workspace(self.root, raw_jp_db=True, include_unmapped_jp_png=True)
        en_root = cfg.active_en_path
        assert en_root is not None
        guard = ProtectedFolderGuard(en_root)
        before_snaps = guard.capture_protected_snapshots()

        module = NameTextureModule()
        res = module.run(cfg, apply_stage=True, recolor=True, render_drafts=True, allow_network=False)

        # Active provenance folders untouched during automated run!
        self.assertEqual(guard.verify_snapshots_unchanged(before_snaps, allow_global_additions=False), [])
        self.assertFalse((en_root / "Re_Color").exists())
        self.assertFalse((en_root / "Re_Image").exists())

        by_id = {d.texture_id: d for d in res.decisions}
        # Exact matches staged under work_dir/Staged_Exact_Match/
        self.assertEqual(by_id[1100].bucket, BUCKET_EXACT_MATCH)
        self.assertTrue(by_id[1100].applied)
        assert by_id[1100].output_path is not None
        self.assertTrue(by_id[1100].output_path.is_file())
        self.assertIn("Staged_Exact_Match", by_id[1100].output_path.parts)

        # Padded exact match (1111 & 1804)
        self.assertTrue(by_id[1111].padded)
        self.assertEqual(by_id[1111].padding_offset, "128,0")
        self.assertEqual(by_id[1804].bucket, BUCKET_EXACT_MATCH)
        self.assertEqual(by_id[1804].voice_en, "M・A・O")

        # Existing in Manual/ respected
        self.assertEqual(by_id[1409].bucket, BUCKET_EXISTING)

        # Recolors staged under Needs_Review_Recolored/
        self.assertEqual(by_id[1152].bucket, BUCKET_NEEDS_RECOLOR)
        self.assertTrue(by_id[1152].recolored)
        self.assertEqual(by_id[1240].bucket, BUCKET_NEEDS_RECOLOR)
        self.assertTrue(by_id[1240].padded)

        # Karin 1185 hard-excluded from draft rendering
        self.assertEqual(by_id[1185].bucket, BUCKET_MISSING_MASTER)
        self.assertFalse(by_id[1185].draft_rendered)
        self.assertFalse((cfg.work_path / "reports/Draft_Rendered/Karin/chara_name_1185.png").exists())

        # Unmapped JP unit 1991 flagged, NEVER rendered as draft
        self.assertEqual(res.unmapped_count, 1)
        self.assertEqual(by_id[1991].bucket, BUCKET_SPECIAL_STYLE)
        self.assertEqual(by_id[1991].mapping_status, "UNMAPPED_JP_NAME")
        self.assertFalse(by_id[1991].draft_rendered)
        with res.reports["unmapped_names"].open("r", encoding="utf-8-sig") as stream:
            unmapped_rows = list(csv.DictReader(stream))
        self.assertEqual(len(unmapped_rows), 1)
        self.assertEqual(unmapped_rows[0]["unit_name_jp"], "未知キャラ")

        # QA validation passes cleanly
        summary = module.validate(cfg, check_git_clean=False, allow_network=False)
        self.assertEqual(summary.staged_exact_count, 5)
        self.assertEqual(summary.staged_exact_padded, 2)
        self.assertEqual(summary.staged_recolor_count, 2)
        self.assertEqual(summary.staged_recolor_padded, 1)
        self.assertEqual(summary.unmapped_jp_count, 1)

        # Promote --apply routes Staged_Exact_Match -> Global (add-only), Recolor -> Re_Color, Drafts -> Re_Image
        manual_before_hash = sha256_file(en_root / "Manual/chara_name_1409.png")
        existing_global_hash = sha256_file(en_root / "Global/Pecorine/chara_name_1058.png")

        promo = module.promote(cfg, apply_changes=True, fan_out=True, allow_network=False)
        self.assertEqual(len(promo.promoted_global), 5)
        self.assertEqual(len(promo.promoted_recolor), 2)
        self.assertGreaterEqual(len(promo.promoted_reimage), 8)

        # Verify pure provenance destinations
        self.assertTrue((en_root / "Global/Pecorine/chara_name_1100.png").is_file())
        self.assertTrue((en_root / "Global/Chieru/chara_name_1205.png").is_file())
        self.assertTrue((en_root / "Re_Color/Akari/chara_name_1152.png").is_file())
        self.assertTrue((en_root / "Re_Color/Akari/chara_name_1240.png").is_file())
        self.assertTrue((en_root / "Re_Image/Lyrael/chara_name_1401.png").is_file())
        self.assertTrue((en_root / "Re_Image/[Colab]/chara_name_1393.png").is_file())
        # Re_Color stays strictly recolors (no exact match 1100 leaked into Re_Color)
        self.assertFalse((en_root / "Re_Color/Pecorine/chara_name_1100.png").exists())
        # Existing Global & Manual files untouched
        self.assertEqual(sha256_file(en_root / "Manual/chara_name_1409.png"), manual_before_hash)
        self.assertEqual(sha256_file(en_root / "Global/Pecorine/chara_name_1058.png"), existing_global_hash)

    def test_va_parity_validator_rejects_conflicting_voices(self) -> None:
        bad_rows = [
            {
                "filename": "chara_name_1393.png",
                "bucket": "EXACT_MATCH",
                "unit_name": "Maho (Garupan)",
                "source_en_path": "Global/Maho/chara_name_1010.png",
                "source_en_voice_jp": "内田真礼",
                "voice_jp": "田中理恵",
            }
        ]
        with self.assertRaises(RuntimeError):
            verify_va_parity(bad_rows)

    def test_approve_single_ignores_excluded_ids_but_blocks_active_ids(self) -> None:
        cfg = populate_sample_workspace(self.root, raw_jp_db=False)
        en_root = cfg.active_en_path
        assert en_root is not None
        # Nested, mixed-case exclusion must match scan_en_name_tree semantics.
        excluded = en_root / "Archive/[dUmP]/chara_name_1100.png"
        write_solid_rgba_png(excluded, 256, 128, (0, 255, 0, 255))
        excluded_hash = sha256_file(excluded)

        module = NameTextureModule()
        result = module.run(cfg, apply_stage=True, recolor=False,
                            render_drafts=False, allow_network=False)
        decision = next(d for d in result.decisions if d.texture_id == 1100)
        self.assertEqual(decision.bucket, BUCKET_EXACT_MATCH)

        # Opting into excluded directories makes this ID count as installed.
        cfg.options.include_excluded_dirs = True
        with self.assertRaises(ProtectedPathError):
            module.approve_single(cfg, decision)
        cfg.options.include_excluded_dirs = False

        dest = module.approve_single(cfg, decision)
        self.assertEqual(dest, en_root / "Global/Pecorine/chara_name_1100.png")
        self.assertEqual(sha256_file(dest), sha256_file(decision.output_path))
        self.assertEqual(sha256_file(excluded), excluded_hash)

        # Once installed, even a changed candidate must never overwrite it.
        installed_hash = sha256_file(dest)
        write_solid_rgba_png(decision.output_path, 256, 128, (0, 0, 255, 255))
        with self.assertRaises(ProtectedPathError):
            module.approve_single(cfg, decision)
        self.assertEqual(sha256_file(dest), installed_hash)
        self.assertEqual(sha256_file(excluded), excluded_hash)

    def test_promote_refuses_to_overwrite_existing_global_file(self) -> None:
        cfg = populate_sample_workspace(self.root, raw_jp_db=False)
        en_root = cfg.active_en_path
        assert en_root is not None
        # Place a staged file colliding with an already-existing Global file (1058)
        staged = cfg.work_path / "Staged_Exact_Match/Pecorine/chara_name_1058.png"
        write_solid_rgba_png(staged, 256, 128, (0, 255, 0, 255))
        orig_hash = sha256_file(en_root / "Global/Pecorine/chara_name_1058.png")

        module = NameTextureModule()
        promo = module.promote(cfg, apply_changes=True, allow_network=False)
        self.assertEqual(len(promo.promoted_global), 0)
        self.assertEqual(len(promo.skipped), 1)
        self.assertEqual(sha256_file(en_root / "Global/Pecorine/chara_name_1058.png"), orig_hash)


if __name__ == "__main__":
    unittest.main()
