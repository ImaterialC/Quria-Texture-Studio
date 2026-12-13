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

    def test_cli_qc_with_ids(self) -> None:
        from quria.core.config import save_config
        cfg_path = self.root / "config.json"
        save_config(self.config, cfg_path)
        self.assertEqual(
            cli_main(["qc", "--config", str(cfg_path), "--ids", "1058", "--offline"]),
            0,
        )
        self.assertTrue((self.config.work_path / "reports/QC/qc.html").is_file())


if __name__ == "__main__":
    unittest.main()
