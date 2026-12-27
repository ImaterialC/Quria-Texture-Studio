"""Local Serif OCR contracts. No native OCR packages, real data, or Qt required."""

import csv
import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from quria.cli.main import main
from quria.core.config import QuriaConfig, load_config, save_config
from quria.core.guards import ProtectedPathError, sha256_file
from quria.modules.serif import _ocr_worker, ocr


class SerifOcrTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config_file = self.root / "config.json"
        self.cfg = QuriaConfig(config_path=self.config_file, active_module="serif")
        self.cfg.sources.jp_textures.local_path = "jp"
        self.cfg.sources.character_text_dir.local_path = "Text/Character"
        self.image = self.root / "jp/chara_serif_142001_03.png"
        self.image.parent.mkdir()
        banner = Image.new("RGBA", (48, 22))
        banner.paste((255, 255, 255, 255), (2, 4, 22, 14))
        banner.save(self.image)
        report = self.cfg.work_path_for("serif") / "reports/manifest.csv"
        report.parent.mkdir(parents=True)
        row = {
            "filename": self.image.name,
            "unit_id": "142001",
            "variant": "03",
            "unit_name": "Alice",
            "unit_name_jp": "アリス",
            "mapping_status": "UNMAPPED_TEXT",
            "bucket": "UNMAPPED_TEXT",
            "jp_path": str(self.image),
            "jp_sha256": sha256_file(self.image),
            "source_text_jp": "",
        }
        with report.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(row))
            writer.writeheader()
            writer.writerow(row)

    def test_alpha_crop_and_single_image_is_preview_only(self):
        with patch.object(ocr, "find_spec", return_value=object()), patch.object(_ocr_worker, "load_engine") as load:
            load.return_value.return_value = " すごい !\n♪★♥...—"
            self.assertEqual(ocr.ocr_single_serif_image(self.image, self.cfg), "すごい！♪★♥…—")
            chunk = load.return_value.call_args.args[0]
            self.assertEqual(chunk.size, (176, 112))
            self.assertEqual(chunk.getpixel((0, 0)), (255, 255, 255))
            self.assertEqual(chunk.getpixel((24, 24)), (0, 0, 0))
        self.assertFalse(self.cfg.serif_dictionary_path.exists())
        self.assertFalse(self.cfg.serif_overrides_path.exists())

    def test_character_match_and_idempotent_rerun(self):
        text = self.root / "Text/Character/1420.txt"
        text.parent.mkdir(parents=True)
        text.write_text("行くよ！=Let's go!\n", encoding="utf-8")
        with patch.object(ocr, "_recognize", return_value=("fake", [{"text": "行くよ!"}])) as read:
            result = ocr.run_serif_ocr(self.cfg, ids={142001})
            self.assertEqual((result.scanned, result.transcribed, result.auto_resolved), (1, 1, 1))
            path = Path(result.dictionary_path)
            before = path.read_bytes()
            self.assertTrue(before.startswith(b"\xef\xbb\xbf"))
            self.assertEqual(ocr.run_serif_ocr(self.cfg).scanned, 0)
            read.assert_called_once()
            self.assertEqual(path.read_bytes(), before)
        with path.open(encoding="utf-8-sig", newline="") as f:
            row, = csv.DictReader(f)
        self.assertEqual((row["variant"], row["jp_text"], row["en_text"]), ("03", "行くよ！", "Let's go!"))
        self.assertFalse(self.cfg.serif_overrides_path.exists())

    def test_refresh_preserves_english_notes_and_other_rows(self):
        self.cfg.sources.serif_dictionary.local_path = "master.csv"
        path = self.cfg.serif_dictionary_path
        path.write_text("filename,jp_text,en_text,custom\n"
                        "chara_serif_100101.png,新しいよ,Other,first\n"
                        f'{self.image.name},古いよ," Keep, please ",last\n', encoding="utf-8")
        with patch.object(ocr, "_recognize", return_value=("fake", [{"text": "新しいよ"}])):
            result = ocr.run_serif_ocr(self.cfg, overwrite_jp=True)
        self.assertEqual(result.auto_resolved, 0)
        with path.open(encoding="utf-8-sig", newline="") as f:
            old, updated = csv.DictReader(f)
        self.assertEqual((old["custom"], updated["custom"]), ("first", "last"))
        self.assertEqual((updated["jp_text"], updated["en_text"]), ("新しいよ", " Keep, please "))

    def test_manual_override_is_excluded_even_when_refreshing(self):
        path = self.cfg.serif_overrides_path
        content = json.dumps({"entries": {"142001_03": {"en": "Manual"}}})
        path.write_text(content, encoding="utf-8")
        with patch.object(ocr, "_recognize") as read:
            self.assertEqual(ocr.run_serif_ocr(self.cfg, overwrite_jp=True).scanned, 0)
            read.assert_not_called()
        self.assertEqual(path.read_text(encoding="utf-8"), content)
        self.assertFalse(self.cfg.serif_dictionary_path.exists())

    def test_configured_worker_and_empty_read(self):
        self.cfg.ocr.python = "tools/ocr python.exe"
        self.cfg.ocr.python_args = ["-B"]
        save_config(self.cfg, self.config_file)
        cfg = load_config(self.config_file)
        self.assertEqual(cfg.ocr, self.cfg.ocr)
        proc = subprocess.CompletedProcess([], 0, '{"results":[{"text":" "}]}', "")
        with patch.object(ocr.subprocess, "run", return_value=proc) as run:
            result = ocr.run_serif_ocr(cfg)
        self.assertEqual(run.call_args.args[0][:2], [str(self.root / "tools/ocr python.exe"), "-B"])
        self.assertFalse(run.call_args.kwargs["shell"])
        self.assertIn(self.image.name, result.failures)
        self.assertFalse(cfg.serif_dictionary_path.exists())

    def test_missing_engine_cli_single_json(self):
        save_config(self.cfg, self.config_file)
        output = io.StringIO()
        with patch.object(ocr, "find_spec", return_value=None), redirect_stdout(output):
            status = main(["serif", "ocr", "--config", str(self.config_file), "--ids", "142001", "--json"])
        self.assertEqual(status, 1)
        result = json.loads(output.getvalue())
        self.assertEqual(result["schema_version"], 1)
        self.assertIn("ocr.python", result["error"])
        self.assertFalse(self.cfg.serif_dictionary_path.exists())

    def test_concurrent_edit_survives_and_duplicate_keys_fail_closed(self):
        path = self.cfg.serif_dictionary_path
        edited = "filename,en_text\n" + self.image.name + ",Saved manually\n"

        def edit_during_ocr(*_):
            path.write_text(edited, encoding="utf-8")
            return "fake", [{"text": "行くよ！"}]

        with (
            patch.object(ocr, "_recognize", side_effect=edit_during_ocr),
            self.assertRaisesRegex(RuntimeError, "changed during OCR"),
        ):
            ocr.run_serif_ocr(self.cfg)
        self.assertEqual(path.read_text(encoding="utf-8"), edited)
        path.write_text(edited + self.image.name + ",Other\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            ocr.run_serif_ocr(self.cfg)

    def test_stale_input_and_protected_destination(self):
        self.image.write_bytes(b"changed")
        with patch.object(ocr, "_recognize") as read:
            self.assertIn(self.image.name, ocr.run_serif_ocr(self.cfg).failures)
            self.cfg.sources.serif_dictionary.local_path = "jp/dictionary.csv"
            with self.assertRaises(ProtectedPathError):
                ocr.run_serif_ocr(self.cfg)
            read.assert_not_called()
