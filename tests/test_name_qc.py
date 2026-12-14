"""Offline Name QC integration and protected-asset regression tests."""

from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from fixtures import populate_sample_workspace
from quria.cli.main import main as cli_main
from quria.core.guards import sha256_file
from quria.core.recolor import PIL_AVAILABLE
from quria.modules.name.module import NameTextureModule
from quria.modules.name.qc import build_name_qc, set_qc_selection


@unittest.skipUnless(PIL_AVAILABLE, "Pillow required for visual QC")
class TestNameQc(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.config = populate_sample_workspace(self.root)
        self.module = NameTextureModule()
        self.reference = self.config.active_en_path / "Global/Pecorine/chara_name_1058.png"
        self.hash_before = sha256_file(self.reference)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_existing_official_gets_candidate_and_portable_html_without_modification(self) -> None:
        result = build_name_qc(
            self.config, self.module._resolve_inputs(self.config, allow_network=False),
            texture_ids={1058}, embed_images=True,
        )
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["rendered"], 1)
        candidate = Path(result["rows"][0]["candidate_path"])
        self.assertTrue(candidate.is_file())
        self.assertNotEqual(candidate.resolve(), self.reference.resolve())
        self.assertEqual(sha256_file(self.reference), self.hash_before)
        html_text = Path(result["gallery"]).read_text(encoding="utf-8")
        self.assertIn("Crunchyroll / Global", html_text)
        self.assertIn("Quria (new rendering)", html_text)
        self.assertIn("data:image/png;base64,", html_text)
        self.assertIn("Propose Quria replacement", html_text)

    def test_qc_metrics_identical_pixels_and_transparent_rgb(self) -> None:
        from PIL import Image
        from quria.modules.name.qc import measure_qc_pair
        a = self.root / "a.png"
        b = self.root / "b.png"
        Image.new("RGBA", (4, 4), (255, 0, 0, 0)).save(a)
        Image.new("RGBA", (4, 4), (0, 255, 0, 0)).save(b)
        self.assertEqual(measure_qc_pair(a, b)["pixel_mae_pct"], "0.000")
        self.assertEqual(measure_qc_pair(a, b)["alpha_iou_pct"], "100.000")
        Image.new("RGBA", (4, 4), (255, 255, 255, 255)).save(b)
        self.assertEqual(measure_qc_pair(a, b)["alpha_iou_pct"], "0.000")
        self.assertEqual(measure_qc_pair(a, b)["pixel_mae_pct"], "100.000")

    def test_repeat_benchmark_preserves_evidence_and_measures_fresh_render(self) -> None:
        resolved = self.module._resolve_inputs(self.config, allow_network=False)
        first = build_name_qc(self.config, resolved, texture_ids={1058})
        row = first["rows"][0]
        first_file = Path(row["candidate_path"])
        first_hash = sha256_file(first_file)
        self.assertTrue((first["run_dir"] / "run.json").is_file())
        self.assertTrue((first["run_dir"] / "qc.html").is_file())
        self.assertEqual(sha256_file(Path(row["reference_snapshot"])), self.hash_before)
        self.assertNotEqual(row["candidate_sha256"], row["reference_sha256"])
        self.assertGreaterEqual(float(row["alpha_iou_pct"]), 0)
        self.assertGreater(float(row["pixel_mae_pct"]), 0)
        second = build_name_qc(self.config, resolved, texture_ids={1058})
        self.assertNotEqual(first["run_id"], second["run_id"])
        self.assertEqual(sha256_file(first_file), first_hash)
        self.assertEqual(second["rows"][0]["candidate_sha256"], first_hash)
        self.assertEqual(sha256_file(self.reference), self.hash_before)
        self.assertIn("Alpha overlap", second["gallery"].read_text(encoding="utf-8"))

    def test_proposal_is_non_destructive_and_survives_regeneration(self) -> None:
        resolved = self.module._resolve_inputs(self.config, allow_network=False)
        build_name_qc(self.config, resolved, texture_ids={1058})
        path = set_qc_selection(self.config, 1058, "PROPOSE_QURIA")
        self.assertTrue(path.is_file())
        with path.open(newline="", encoding="utf-8") as stream:
            entries = list(csv.DictReader(stream))
        self.assertEqual(entries[0]["selection"], "PROPOSE_QURIA")
        regenerated = build_name_qc(self.config, resolved, texture_ids={1058})
        self.assertEqual(regenerated["rows"][0]["selection"], "PROPOSE_QURIA")
        self.assertEqual(sha256_file(self.reference), self.hash_before)

    def test_selection_preserves_relative_html_and_accepts_override(self) -> None:
        self.config.options.embed_gallery_images = False
        resolved = self.module._resolve_inputs(self.config, allow_network=False)
        result = build_name_qc(self.config, resolved, texture_ids={1058},
                               embed_images=False)
        gallery = result["gallery"]
        archived = result["run_dir"] / "qc.html"
        archived_hash = sha256_file(archived)
        self.assertNotIn("data:image/png;base64,", gallery.read_text(encoding="utf-8"))

        set_qc_selection(self.config, 1058, "PROPOSE_QURIA")
        html_text = gallery.read_text(encoding="utf-8")
        self.assertNotIn("data:image/png;base64,", html_text)
        self.assertIn(f'src="runs/{result["run_id"]}/Original/chara_name_1058.png"', html_text)
        self.assertIn(f'src="runs/{result["run_id"]}/Generated/chara_name_1058.png"', html_text)
        self.assertIn('value="PROPOSE_QURIA" selected', html_text)

        set_qc_selection(self.config, 1058, "KEEP", embed_images=True)
        self.assertIn("data:image/png;base64,", gallery.read_text(encoding="utf-8"))
        self.assertFalse(self.config.options.embed_gallery_images)
        self.assertEqual(sha256_file(archived), archived_hash)
        self.assertEqual(sha256_file(self.reference), self.hash_before)

    def test_manual_is_excluded_and_unsafe_choice_rejected(self) -> None:
        result = build_name_qc(
            self.config, self.module._resolve_inputs(self.config, allow_network=False),
            texture_ids={1409, 1058},
        )
        self.assertEqual({r["texture_id"] for r in result["rows"]}, {"1058"})
        with self.assertRaises(ValueError):
            set_qc_selection(self.config, 1409, "PROPOSE_QURIA")
        with self.assertRaises(ValueError):
            set_qc_selection(self.config, 1058, "DELETE_OFFICIAL")

    def test_wrong_serif_or_provenance_root_and_empty_qc_are_rejected(self) -> None:
        resolved = self.module._resolve_inputs(self.config, allow_network=False)
        with self.assertRaisesRegex(ValueError, "No matching official"):
            build_name_qc(self.config, resolved, texture_ids={999999})
        wrong = self.root / "Alpha/Serif/Crunchyroll"
        wrong.mkdir(parents=True)
        self.config.outputs.active_en_dir = str(wrong)
        self.assertFalse(self.module.preflight(self.config).ok)
        with self.assertRaisesRegex(ValueError, "Serif"):
            build_name_qc(self.config, resolved)

    def test_nested_jp_source_works_in_run_preview_and_validation(self) -> None:
        jp_root = Path(self.config.sources.jp_textures.local_path)
        nested = jp_root / "nested"
        nested.mkdir()
        for path in jp_root.glob("*.png"):
            path.rename(nested / path.name)
        self.assertTrue(self.module.preflight(self.config).ok)
        result = self.module.run(self.config, apply_stage=True, recolor=True,
                                 render_drafts=True, allow_network=False)
        self.assertGreater(len(result.decisions), 0)
        preview = self.module.build_previews(self.config, embed_images=False, allow_network=False)
        self.assertGreater(preview["jp_ref_copied"], 0)
        self.module.validate(self.config, check_git_clean=False, allow_network=False)

    def test_empty_jp_source_cannot_generate_empty_gallery(self) -> None:
        empty = self.root / "empty_jp"
        empty.mkdir()
        self.config.sources.jp_textures.local_path = str(empty)
        self.assertFalse(self.module.preflight(self.config).ok)
        with self.assertRaisesRegex(ValueError, "No chara_name"):
            self.module.run(self.config, allow_network=False)
        reports = self.config.work_path / "reports"
        reports.mkdir(parents=True, exist_ok=True)
        (reports / "manifest.csv").write_text("texture_id,filename\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "0 assets"):
            self.module.build_previews(self.config, allow_network=False)

    def test_cli_qc_with_ids(self) -> None:
        from quria.core.config import save_config
        cfg_path = self.root / "config.json"
        self.config.sources.jp_textures.local_path = ""  # QC does not depend on a JP image source.
        save_config(self.config, cfg_path)
        self.assertEqual(
            cli_main(["qc", "--config", str(cfg_path), "--ids", "1058", "--offline"]),
            0,
        )
        self.assertTrue((self.config.work_path / "reports/QC/qc.html").is_file())


if __name__ == "__main__":
    unittest.main()
