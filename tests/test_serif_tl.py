"""Offline translation loop contracts. No network, local credentials or Qt required."""

import base64
import csv
import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from quria.cli.main import main
from quria.core import github_tl as github
from quria.core.config import (
    QuriaConfig,
    config_from_dict,
    config_to_dict,
    load_config,
    save_config,
)
from quria.core.guards import ProtectedPathError
from quria.modules.serif import tl_sync as tl

HEADER = "filename,en_text,lore_notes\n"
NAME = "chara_serif_142001_03.png"
SECRET = "fake-credential-never-echo"
SHA = "a" * 40


def response(payload, tag=None):
    stream = io.BytesIO(json.dumps(payload).encode())
    stream.headers = {"ETag": tag}
    return stream


def http_error(code):
    return HTTPError("https://api.github.com/", code, SECRET, {}, io.BytesIO(SECRET.encode()))


class SerifTranslationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config_path = self.root / "config.json"
        self.cfg = QuriaConfig(config_path=self.config_path)
        self.cfg.sources.serif_dictionary.local_path = "master.csv"
        self.dictionary = self.cfg.serif_dictionary_path
        self.dictionary.write_text(
            "filename,jp_text,en_text,lore_notes,extra\n"
            f"{NAME},行くよ！,,keep,custom\n"
            "chara_serif_100101.png,大好き,Existing,,other\n"
            "chara_serif_100201.png,,,,\n", encoding="utf-8-sig",
        )
        self.local = self.root / "batch_07_out.csv"
        save_config(self.cfg, self.config_path)

    def test_portable_settings_allowlist(self):
        cfg = config_from_dict({"github_tl": {"branch": "tl/session", "enabled": True, "token": SECRET}})
        save_config(cfg, self.config_path)
        self.assertNotIn(SECRET, self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(load_config(self.config_path).github_tl, cfg.github_tl)
        self.assertEqual(config_to_dict(cfg)["github_tl"]["path_prefix"], "Quria/SerifTL")
        for key, value in (("branch", "x..y"), ("repo", "https://example.com/x"), ("enabled", "false"),
                           ("path_prefix", "../other"), ("glossary_path", "/absolute")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                config_from_dict({"github_tl": {key: value}})

    @patch.object(github.request, "urlopen")
    @patch.object(github, "resolve_token", return_value=None)
    def test_inline_export(self, token, send):
        result = tl.export_serif_tl_batch(self.cfg)
        token.assert_not_called()
        fallback = tl.export_serif_tl_batch(self.cfg, push=True)
        send.assert_not_called()
        self.assertEqual(result.prompt, fallback.prompt)
        self.assertEqual((result.rows, result.missing_jp), (1, 1))
        self.assertTrue(Path(result.local_path).read_bytes().startswith(b"\xef\xbb\xbf"))
        self.assertIn("行くよ！", result.prompt)
        self.assertNotIn("Existing", result.prompt)
        self.assertIn("get_file_contents", result.prompt)
        self.assertIn("create_or_update_file", result.prompt)
        self.assertIn(f"batches_out/{Path(result.local_path).stem}_out.csv", result.prompt)

    @patch.dict(github.os.environ, {"QURIA_GITHUB_TOKEN": SECRET})
    @patch.object(github.request, "urlopen")
    def test_pinned_put_and_redacted_fallback(self, send):
        send.return_value = response({"commit": {"sha": SHA}, "content": {"sha": "b" * 40}})
        request = tl.export_serif_tl_batch(self.cfg, push=True, ids={142001})
        self.assertIn(f"/blob/{SHA}/Quria/SerifTL/batches_in/", request.prompt)
        self.assertNotIn("行くよ！", request.prompt)
        req = send.call_args.args[0]
        self.assertEqual(req.get_method(), "PUT")
        self.assertEqual(req.get_header("Authorization"), "Bearer " + SECRET)
        self.assertEqual(base64.b64decode(json.loads(req.data)["content"]), Path(request.local_path).read_bytes())
        for failure in (http_error(403), OSError(SECRET)):
            send.side_effect = failure
            out = io.StringIO()
            with redirect_stdout(out):
                status = main(["serif", "tl-export", "--config", str(self.config_path), "--push", "--json"])
            self.assertEqual(status, 0)
            self.assertNotIn(SECRET, out.getvalue())
            self.assertIn("行くよ！", json.loads(out.getvalue())["prompt"])

    @patch.dict(github.os.environ, {}, clear=True)
    @patch.object(github.subprocess, "run")
    def test_noninteractive_credential_fallback(self, run):
        run.side_effect = [subprocess.TimeoutExpired("git", 10), subprocess.CompletedProcess([], 0, SECRET)]
        self.assertEqual(github.resolve_token(), SECRET)
        first, second = run.call_args_list
        self.assertEqual(first.kwargs["env"]["GCM_INTERACTIVE"], "never")
        self.assertIn("host=github.com", first.kwargs["input"])
        self.assertFalse(second.kwargs["shell"])
        self.assertEqual(second.kwargs["timeout"], 10)

    @patch.object(github, "resolve_token", side_effect=AssertionError("Public read requested credentials"))
    @patch.object(github.request, "urlopen")
    def test_pending_survives_304_then_idempotent(self, send, _token):
        filename = "batch_out.csv"
        csv_bytes = (HEADER + f"{NAME},Let's go!♪,note\n").encode()
        send.side_effect = [
            response([{"type": "file", "name": filename, "sha": SHA}], '"v1"'),
            response({"encoding": "base64", "content": base64.b64encode(csv_bytes).decode(), "sha": SHA}),
            http_error(304), http_error(304), http_error(404),
        ]
        before = self.dictionary.read_bytes()
        self.assertEqual(tl.check_github_serif_tl(self.cfg).result.actionable, 1)
        self.assertEqual(self.dictionary.read_bytes(), before)
        self.assertEqual(tl.sync_github_serif_tl(self.cfg, apply=True).imported, 1)
        self.assertEqual(send.call_args.args[0].get_header("If-none-match"), '"v1"')
        self.assertEqual(tl.check_github_serif_tl(self.cfg).result.actionable, 0)
        ledger = json.loads((self.cfg.work_path_for("serif") / "github_tl_state.json").read_text(encoding="utf-8"))
        self.assertEqual(ledger["imported_files"]["Quria/SerifTL/batches_out/" + filename]["blob_sha"], SHA)
        self.assertFalse(tl.check_github_serif_tl(self.cfg).batches)
        for call in send.call_args_list:
            self.assertFalse(call.args[0].has_header("Authorization"))

    @patch.object(github, "get_file_text")
    @patch.object(github, "list_directory")
    def test_changed_blob_and_stale_review(self, listing, get):
        def entry(sha):
            return [{"type": "file", "name": "batch_out.csv", "sha": sha}], None

        listing.side_effect = [entry(SHA), entry("b" * 40), entry("c" * 40)]
        get.side_effect = [(HEADER + f"{NAME},{text},\n", sha * 40) for text, sha in
                           (("One", "a"), ("Two", "b"), ("Three", "c"))]
        old = tl.check_github_serif_tl(self.cfg)
        newer = tl.check_github_serif_tl(self.cfg)
        with self.assertRaisesRegex(RuntimeError, "selection changed"):
            tl.sync_github_serif_tl(self.cfg, checked=old, apply=True)
        self.assertEqual(tl.sync_github_serif_tl(self.cfg, checked=newer, apply=True).imported, 1)
        self.assertEqual(tl.check_github_serif_tl(self.cfg).result.overwrites, 1)

    def test_local_cli_validation_merge_and_force(self):
        self.local.write_text(
            HEADER + f'{NAME},"Let’s\n go!♪",new\n'
            "chara_serif_100101.png,Replacement,\n"
            "../chara_serif_100301.png,No,\n"
            "chara_serif_100401.png,猫,\n"
            "chara_serif_100501.png, ,\n"
            "chara_serif_100601.png,No\x00,\n"
            f"chara_serif_100701.png,{'x' * 301},\n", encoding="utf-8-sig",
        )
        before = self.dictionary.read_bytes()
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(["serif", "tl-sync", "--file", str(self.local), "--config", str(self.config_path), "--json"])
        self.assertEqual(code, 1)
        self.assertEqual(len(json.loads(output.getvalue())["rejected_rows"]), 5)
        self.assertEqual(before, self.dictionary.read_bytes())
        result = tl.import_local_serif_csv(self.cfg, self.local, apply=True)
        self.assertEqual((result.imported, result.overwrites), (1, 1))
        with self.dictionary.open(encoding="utf-8-sig", newline="") as stream:
            added, existing, empty = csv.DictReader(stream)
        self.assertEqual((added["en_text"], added["lore_notes"], added["extra"]), ("Let’s go!♪", "keep", "custom"))
        self.assertEqual(existing["en_text"], "Existing")
        self.assertEqual(empty["en_text"], "")
        self.assertEqual(tl.import_local_serif_csv(self.cfg, self.local, apply=True, force=True).imported, 1)
        self.assertIn("Replacement", self.dictionary.read_text(encoding="utf-8-sig"))

    def test_conflicts_manual_override_and_protected_paths(self):
        self.local.write_text(HEADER + f"{NAME},One,\n{NAME},Two,\nchara_serif_100101.png,Three,\n", encoding="utf-8")
        self.cfg.serif_overrides_path.write_text('{"entries":{"100101":{"en":"Manual"}}}', encoding="utf-8")
        before = self.dictionary.read_bytes()
        result = tl.import_local_serif_csv(self.cfg, self.local, apply=True, force=True)
        self.assertEqual((result.imported, len(result.rejected_rows)), (0, 2))
        self.assertEqual(before, self.dictionary.read_bytes())
        self.cfg.sources.serif_dictionary.local_path = "Manual/master.csv"
        with self.assertRaises(ProtectedPathError):
            tl.import_local_serif_csv(self.cfg, self.local, apply=True)
