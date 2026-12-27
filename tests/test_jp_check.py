"""Offline tests for `quria jp check`: Kyouka boundary, JP coverage, and CLI contract."""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from quria.cli.main import main as cli_main
from quria.core.config import (
    KyoukaSyncConfig,
    QuriaConfig,
    SourcesConfig,
    SourceSpec,
    config_from_dict,
)
from quria.core.jp_check import JPChecker

STUB_LAUNCHER = '''\
import json
import sys
import time
from pathlib import Path

here = Path.cwd()


def mode_for(cmd):
    path = here / ("stub_mode_" + cmd + ".txt")
    return path.read_text(encoding="utf-8").strip() if path.is_file() else "ok"


def fail(mode):
    if mode == "garbage":
        sys.stdout.write("this is not json at all\\n")
        sys.exit(0)
    if mode == "partial":
        sys.stdout.write('{"schema_version": 1, "status": "ok", "entries": [')
        sys.exit(1)
    if mode == "exit2":
        sys.exit(2)
    if mode == "errjson":
        sys.stdout.write(json.dumps({"schema_version": 1, "status": "error", "error": "boom"}))
        sys.exit(1)
    if mode == "badschema":
        sys.stdout.write(json.dumps({"schema_version": 2, "status": "ok"}))
        sys.exit(0)
    if mode == "hang":
        time.sleep(120)


if "--update-master-db" in sys.argv:
    m = mode_for("check")
    if m != "ok":
        fail(m)
    sys.stdout.buffer.write((here / "check_db_response.json").read_bytes())
    sys.exit(0)

if "--list-bundles" in sys.argv:
    m = mode_for("list")
    if m != "ok":
        fail(m)
    sys.stdout.buffer.write((here / "inventory_response.json").read_bytes())
    sys.exit(0)

sys.exit(3)
'''

VERSION = "10071920"
APP_VERSION = "1.0.148"


def check_db_payload(
    root: Path,
    *,
    status: str = "up_to_date",
    app: str = APP_VERSION,
    remote: str | None = VERSION,
    active: str | None = VERSION,
    db_path: Path | None = None,
    provider: str = "official_cdb",
    updated: bool = False,
    warnings: list[str] | None = None,
) -> dict:
    return {
        "schema_version": 1,
        "application_version": app,
        "status": status,
        "updated": updated,
        "provider": provider,
        "db_path": str((db_path or root / "master.db").resolve()),
        "previous_truth_version": active,
        "truth_version": remote,
        "warnings": warnings or [],
        "error": None,
    }


def inventory_payload(version: str, names: list[str]) -> dict:
    entries = [
        {
            "name": name,
            "raw_path": "a/" + name,
            "manifest": "unit2_assetmanifest",
            "kind": "asset_bundle",
            "size_bytes": 1,
            "content_md5": "0" * 32,
        }
        for name in names
    ]
    return {
        "schema_version": 1,
        "application_version": APP_VERSION,
        "command": "list_bundles",
        "status": "ok",
        "truth_version": version,
        "manifest_filter": "^unit2_assetmanifest$",
        "manifests_matched": ["unit2_assetmanifest"],
        "complete": True,
        "count": len(entries),
        "warnings": [],
        "error": None,
        "entries": entries,
    }


FULL_BUNDLES = [
    "unit_chara_name_1001.unity3d",
    "unit_chara_name_1002.unity3d",
    "unit_chara_serif_100101.unity3d",
    "unit_chara_serif_100101_01.unity3d",
]
FULL_PNGS = [
    "chara_name_1001.png",
    "chara_name_1002.png",
    "chara_serif_100101.png",
    "chara_serif_100101_01.png",
]


class JpCheckFixture(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.kroot = self.root / "kyouka"
        self.kroot.mkdir()
        (self.kroot / "kyouka_asset_explorer.py").write_text(STUB_LAUNCHER, encoding="utf-8")
        self.db = self.kroot / "master.db"
        self.db.write_bytes(b"SQLite format 3\x00" + b"\x00" * 64)
        self.jp = self.root / "jptex"
        self.jp.mkdir()
        self.checker = JPChecker()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write_json(self, name: str, payload: dict | str) -> None:
        path = self.kroot / name
        if isinstance(payload, str):
            path.write_text(payload, encoding="utf-8")
        else:
            path.write_text(json.dumps(payload), encoding="utf-8")

    def respond_ok(self, *, status="up_to_date", bundles=None, pngs=None, **kw) -> None:
        names = FULL_BUNDLES if bundles is None else bundles
        files = FULL_PNGS if pngs is None else pngs
        self.write_json("check_db_response.json", check_db_payload(self.kroot, status=status, **kw))
        self.write_json("inventory_response.json", inventory_payload(VERSION, names))
        for png in files:
            (self.jp / png).write_bytes(b"\x89PNG\r\n\x1a\n" + b"fixture")

    def config(self, *, pin: int | None = None, db_path: Path | None = None,
               jp_path: Path | None = None, kyouka_root: Path | None = None) -> QuriaConfig:
        kroot = kyouka_root or self.kroot
        if pin is not None:
            (kroot / "kyouka_config.json").write_text(json.dumps({"version": pin}), encoding="utf-8")
        return QuriaConfig(
            kyouka_sync=KyoukaSyncConfig(
                root=str(kroot), python=sys.executable, python_args=[]
            ),
            sources=SourcesConfig(
                master_db=SourceSpec(
                    local_path=str(db_path or self.db), prefer="local_only"
                ),
                jp_textures=SourceSpec(
                    local_path=str(jp_path or self.jp), prefer="local_only"
                ),
            ),
        )

    def test_complete_coverage_reports_versions_and_no_missing(self) -> None:
        self.respond_ok()
        report = self.checker.check(self.config())
        self.assertEqual(report.db_status, "up_to_date")
        self.assertEqual(report.active_version, VERSION)
        self.assertEqual(report.remote_version, VERSION)
        self.assertEqual(report.kyouka_version, APP_VERSION)
        self.assertEqual(report.coverage, "complete")
        self.assertEqual(report.missing, {"name": [], "serif": []})
        self.assertEqual(report.unresolved, [])
        self.assertEqual(report.warnings, [])

    def test_missing_serif_variant_is_the_only_reported_gap(self) -> None:
        pngs = [p for p in FULL_PNGS if p != "chara_serif_100101_01.png"]
        self.respond_ok(pngs=pngs)
        report = self.checker.check(self.config())
        self.assertEqual(report.coverage, "missing")
        self.assertEqual(report.missing["name"], [])
        self.assertEqual(report.missing["serif"], ["unit_chara_serif_100101_01.unity3d"])

    def test_undecodable_png_still_counts_as_present(self) -> None:
        # jp check verifies file presence, not pixel decodability.
        self.respond_ok()
        (self.jp / "chara_name_1001.png").write_bytes(b"this is not a png")
        report = self.checker.check(self.config())
        self.assertEqual(report.coverage, "complete")
        self.assertEqual(report.missing["name"], [])

    def test_duplicate_and_malformed_bundles_are_unresolved_not_missing(self) -> None:
        bundles = FULL_BUNDLES + [
            "unit_chara_name_1001.unity3d",          # duplicate -> ambiguous
            "unit_chara_name_1003",                  # not .unity3d
            "unit_chara_name_bad!name.unity3d",      # png fails NAME_RE
            "unit_chara_serif_100102_99_extra.unity3d",  # png fails SERIF_RE
        ]
        self.respond_ok(bundles=bundles)
        report = self.checker.check(self.config())
        self.assertEqual(report.coverage, "unverified")
        self.assertEqual(report.missing, {"name": [], "serif": []})
        self.assertCountEqual(
            report.unresolved,
            [
                "unit_chara_name_1001.unity3d",
                "unit_chara_name_1003",
                "unit_chara_name_bad!name.unity3d",
                "unit_chara_serif_100102_99_extra.unity3d",
            ],
        )

    def test_missing_master_db_reports_missing_status(self) -> None:
        self.respond_ok()
        self.db.unlink()
        report = self.checker.check(self.config())
        self.assertEqual(report.db_status, "missing")
        self.assertIsNone(report.active_version)
        self.assertEqual(report.coverage, "unknown")
        self.assertTrue(any("No installed Master DB" in w for w in report.warnings))

    def test_mismatched_db_path_is_rejected(self) -> None:
        self.respond_ok(db_path=self.root / "other.db")
        (self.root / "other.db").write_bytes(b"x")
        report = self.checker.check(self.config())
        self.assertEqual(report.coverage, "unknown")
        self.assertTrue(any("different Master DB paths" in w for w in report.warnings))
        self.assertEqual(report.kyouka_db_path, str((self.root / "other.db").resolve()))
        self.assertIn(str(self.db.resolve()), report.warnings[-1])
        self.assertIn(report.kyouka_db_path, report.warnings[-1])

    def test_missing_kyouka_root_and_missing_launcher_file(self) -> None:
        report = self.checker.check(self.config(kyouka_root=self.root / "nope"))
        self.assertEqual(report.coverage, "unknown")
        self.assertTrue(any("kyouka_sync.root" in w for w in report.warnings))

        empty = self.root / "empty_kyouka"
        empty.mkdir()
        report = self.checker.check(self.config(kyouka_root=empty))
        self.assertTrue(any("kyouka_sync.root" in w for w in report.warnings))

    def test_offline_fresh_instance_reports_unknown_then_cached_reuse(self) -> None:
        self.respond_ok()
        online = self.checker.check(self.config())
        self.assertEqual(online.coverage, "complete")

        # Kyouka goes offline; same checker + same root/version reuses inventory.
        self.write_json(
            "check_db_response.json",
            check_db_payload(self.kroot, status="offline_fallback", remote=None),
        )
        cached = self.checker.check(self.config())
        self.assertEqual(cached.coverage, "complete")
        self.assertIsNone(cached.remote_version)
        self.assertEqual(cached.db_status, "offline_fallback")
        self.assertTrue(any("JP service unavailable" in w for w in cached.warnings))

        # A fresh checker has no confirmed offline inventory.
        fresh = JPChecker().check(self.config())
        self.assertEqual(fresh.coverage, "unknown")
        self.assertTrue(any("No confirmed inventory" in w for w in fresh.warnings))

    def test_offline_cache_is_scoped_to_root_and_truth_version(self) -> None:
        self.respond_ok()
        self.assertEqual(self.checker.check(self.config()).coverage, "complete")
        self.write_json(
            "check_db_response.json",
            check_db_payload(self.kroot, status="offline_fallback", remote=None),
        )

        # Same root and same TruthVersion still hits the cache while offline.
        self.assertEqual(self.checker.check(self.config()).coverage, "complete")

        # Same root but a different installed TruthVersion -> cache miss.
        self.write_json(
            "check_db_response.json",
            check_db_payload(
                self.kroot, status="offline_fallback", remote=None, active="10071000"
            ),
        )
        report = self.checker.check(self.config())
        self.assertEqual(report.coverage, "unknown")
        self.assertTrue(any("No confirmed inventory" in w for w in report.warnings))

        # A different Kyouka root -> different cache key.
        kroot2 = self.root / "kyouka2"
        kroot2.mkdir()
        (kroot2 / "kyouka_asset_explorer.py").write_text(STUB_LAUNCHER, encoding="utf-8")
        db2 = kroot2 / "master.db"
        db2.write_bytes(b"SQLite format 3\x00" + b"\x00" * 64)
        (kroot2 / "check_db_response.json").write_text(
            json.dumps(
                check_db_payload(
                    kroot2, status="offline_fallback", remote=None, db_path=db2
                )
            ),
            encoding="utf-8",
        )
        cfg2 = QuriaConfig(
            kyouka_sync=KyoukaSyncConfig(
                root=str(kroot2), python=sys.executable, python_args=[]
            ),
            sources=SourcesConfig(
                master_db=SourceSpec(local_path=str(db2), prefer="local_only"),
                jp_textures=SourceSpec(local_path=str(self.jp), prefer="local_only"),
            ),
        )
        report2 = self.checker.check(cfg2)
        self.assertEqual(report2.coverage, "unknown")
        self.assertTrue(any("No confirmed inventory" in w for w in report2.warnings))

    def test_version_pin_marks_pinned_and_skips_remote(self) -> None:
        self.respond_ok()
        report = self.checker.check(self.config(pin=7))
        self.assertEqual(report.db_status, "pinned")
        self.assertIsNone(report.remote_version)
        self.assertEqual(report.coverage, "complete")
        self.assertTrue(any("pinned to 7" in w for w in report.warnings))

    def test_update_available_without_warnings_uses_remote_version(self) -> None:
        self.respond_ok(status="update_available", remote="10072000", active=VERSION)
        report = self.checker.check(self.config())
        self.assertEqual(report.db_status, "update_available")
        self.assertEqual(report.remote_version, "10072000")
        self.assertEqual(report.active_version, VERSION)
        self.assertEqual(report.coverage, "complete")

    def test_update_available_with_warnings_is_treated_as_offline(self) -> None:
        self.respond_ok(
            status="update_available",
            remote="10072000",
            warnings=["CDN unreachable; using cached index"],
        )
        report = JPChecker().check(self.config())
        self.assertIsNone(report.remote_version)
        self.assertTrue(any("JP service unavailable" in w for w in report.warnings))
        self.assertEqual(report.coverage, "unknown")

    def test_old_kyouka_application_version_blocks_coverage(self) -> None:
        self.respond_ok(app="1.0.147")
        report = self.checker.check(self.config())
        self.assertEqual(report.coverage, "unknown")
        self.assertTrue(any("1.0.148 or newer" in w for w in report.warnings))

    def test_timeout_bad_json_and_launcher_failures(self) -> None:
        self.respond_ok()
        good = self.checker.check(self.config())
        self.assertEqual(good.coverage, "complete")

        for mode, fragment in (
            ("garbage", "Invalid Kyouka JSON"),
            ("partial", "Invalid Kyouka JSON"),
            ("exit2", "rejected the command"),
            ("errjson", "failed"),
            ("badschema", "schema"),
        ):
            (self.kroot / "stub_mode_check.txt").write_text(mode, encoding="utf-8")
            report = JPChecker().check(self.config())
            self.assertEqual(report.coverage, "unknown", mode)
            self.assertTrue(
                any(fragment in w for w in report.warnings),
                f"{mode}: {report.warnings}",
            )
            (self.kroot / "stub_mode_check.txt").unlink()

        # subprocess.TimeoutExpired path (60s real timeout is covered by mock here).
        with patch(
            "quria.core.kyouka.subprocess.run",
            side_effect=subprocess.TimeoutExpired(cmd="kyouka", timeout=60),
        ):
            report = JPChecker().check(self.config())
        self.assertEqual(report.coverage, "unknown")
        self.assertTrue(any("timed out" in w for w in report.warnings))

    def test_inventory_mismatch_and_bad_records(self) -> None:
        cases = {
            "wrong_version": inventory_payload("99999999", FULL_BUNDLES),
            "incomplete": {**inventory_payload(VERSION, FULL_BUNDLES), "complete": False},
            "bad_count": {**inventory_payload(VERSION, FULL_BUNDLES), "count": 999},
            "bad_entry": inventory_payload(
                VERSION, FULL_BUNDLES
            ) | {"entries": [{"name": "unit_chara_name_1001.unity3d"}]},
            "empty": inventory_payload(VERSION, []),
        }
        for label, payload in cases.items():
            with self.subTest(case=label):
                self.write_json("check_db_response.json", check_db_payload(self.kroot))
                self.write_json("inventory_response.json", payload)
                report = JPChecker().check(self.config())
                self.assertEqual(report.coverage, "unknown", label)
                self.assertTrue(report.warnings, label)

    def test_check_is_read_only_for_db_config_and_textures(self) -> None:
        self.respond_ok()
        watched = [self.db, self.kroot / "kyouka_config.json", self.kroot / "check_db_response.json"]
        before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in watched if p.is_file()}
        jp_files = sorted(self.jp.rglob("*"))
        jp_before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in jp_files if p.is_file()}

        self.assertEqual(self.checker.check(self.config()).coverage, "complete")

        for p, digest in before.items():
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), digest, p)
        for p, (data, mtime) in jp_before.items():
            self.assertEqual(p.read_bytes(), data, p)
            self.assertEqual(p.stat().st_mtime_ns, mtime, p)
        self.assertEqual(sorted(self.jp.rglob("*")), jp_files)

    def test_kyouka_sync_config_parse_validation(self) -> None:
        with self.assertRaises(ValueError):
            KyoukaSyncConfig.parse("not-a-dict")
        with self.assertRaises(ValueError):
            KyoukaSyncConfig.parse({"python": ""})
        with self.assertRaises(ValueError):
            KyoukaSyncConfig.parse({"python_args": "-X"})
        parsed = KyoukaSyncConfig.parse({"root": "D:/kyouka", "python": "python", "python_args": ["-B"]})
        self.assertEqual(parsed.root, "D:/kyouka")
        self.assertEqual(parsed.python_args, ["-B"])
        cfg = config_from_dict({"kyouka_sync": {"root": "x", "python": "python"}})
        self.assertIsInstance(cfg.kyouka_sync, KyoukaSyncConfig)
        self.assertEqual(cfg.kyouka_sync.root, "x")

    def test_cli_text_and_json_output_and_exit_codes(self) -> None:
        self.respond_ok()
        cfg_path = self.root / "config.json"
        cfg_path.write_text(json.dumps({
            "schema_version": 1,
            "kyouka_sync": {
                "root": str(self.kroot),
                "python": sys.executable,
                "python_args": [],
            },
            "sources": {
                "master_db": {"local_path": str(self.db), "prefer": "local_only"},
                "jp_textures": {"local_path": str(self.jp), "prefer": "local_only"},
            },
        }), encoding="utf-8")

        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = cli_main(["jp", "check", "--config", str(cfg_path)])
        self.assertEqual(rc, 0)
        text = out.getvalue()
        self.assertIn("Master DB: up_to_date", text)
        self.assertIn(f"Installed: {VERSION}", text)
        self.assertIn(f"Remote: {VERSION}", text)
        self.assertIn("JP texture coverage: complete", text)
        self.assertIn("Name missing: 0", text)
        self.assertIn("Serif missing: 0", text)
        self.assertEqual(err.getvalue(), "")

        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = cli_main(["jp", "check", "--config", str(cfg_path), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(payload["coverage"], "complete")
        self.assertEqual(payload["missing"], {"name": [], "serif": []})

        # Missing coverage -> still exit 0 but coverage=missing in both formats.
        (self.jp / "chara_serif_100101_01.png").unlink()
        out = io.StringIO()
        with redirect_stdout(out):
            rc = cli_main(["jp", "check", "--config", str(cfg_path)])
        self.assertEqual(rc, 0)
        self.assertIn("JP texture coverage: missing", out.getvalue())
        self.assertIn("unit_chara_serif_100101_01.unity3d", out.getvalue())

        # Unknown coverage / unreachable Kyouka -> exit 1.
        bad_cfg = self.root / "bad.json"
        bad_cfg.write_text(json.dumps({"schema_version": 1}), encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = cli_main(["jp", "check", "--config", str(bad_cfg)])
        self.assertEqual(rc, 1)
        self.assertIn("JP texture coverage: unknown", out.getvalue())
        self.assertIn("kyouka_sync.root", err.getvalue())

        out = io.StringIO()
        with redirect_stdout(out):
            rc = cli_main(["jp", "check", "--config", str(self.root / "missing.json"), "--json"])
        self.assertEqual(rc, 1)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["coverage"], "unknown")
        self.assertTrue(any("Configuration error" in w for w in payload["warnings"]))

        # Pinned Kyouka has no remote version -> exit 1 even when coverage completes.
        (self.kroot / "kyouka_config.json").write_text(json.dumps({"version": 3}), encoding="utf-8")
        (self.jp / "chara_serif_100101_01.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"fixture")
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = cli_main(["jp", "check", "--config", str(cfg_path)])
        self.assertEqual(rc, 1)
        self.assertIn("JP texture coverage: complete", out.getvalue())
        self.assertIn("pinned to 3", err.getvalue())


if __name__ == "__main__":
    unittest.main()
