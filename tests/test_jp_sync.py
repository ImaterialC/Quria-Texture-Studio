"""Offline tests for `quria jp sync`: Kyouka boundary, locking, repair, and CLI contract."""

from __future__ import annotations

import base64
import hashlib
import io
import json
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
    load_config,
    save_config,
)
from quria.core.database import source_lock
from quria.core.jp_sync import sync_jp

STUB_SYNC_LAUNCHER = r'''
import base64
import json
import sys
from pathlib import Path

here = Path.cwd()
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
    "+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
EFFECTIVE = {
    "mode": "skip", "enable_convert": True, "convert_images": True,
    "image_format": ".png", "flatten_extracted_output": False,
    "prefix_extracted_filenames": False, "content_profile": "images",
    "delete_raw_after_convert": False,
}


def mode_for(cmd):
    path = here / ("stub_mode_" + cmd + ".txt")
    return path.read_text(encoding="utf-8").strip() if path.is_file() else "ok"


def fail(mode):
    if mode == "garbage":
        sys.stdout.write("this is not json at all\n")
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


def bump(name):
    path = here / name
    count = int(path.read_text()) + 1 if path.is_file() else 1
    path.write_text(str(count))
    return count


def emit(payload, code=0):
    sys.stdout.write(json.dumps(payload))
    sys.exit(code)


if "--update-master-db" in sys.argv:
    if "--check-only" in sys.argv:
        bump("probe_count.txt")
        m = mode_for("check")
        if m != "ok":
            fail(m)
        sys.stdout.buffer.write((here / "check_db_response.json").read_bytes())
        sys.exit(0)
    m = mode_for("update")
    if m != "ok":
        fail(m)
    payload = json.loads((here / "update_response.json").read_bytes())
    if payload.get("provider") == "official_cdb" and payload.get("status") in ("updated", "rebuilt_local"):
        # A successful update makes the next read-only check report up_to_date.
        flipped = dict(payload)
        flipped["status"] = "up_to_date"
        flipped["updated"] = False
        flipped["previous_truth_version"] = payload.get("truth_version")
        (here / "check_db_response.json").write_text(json.dumps(flipped), encoding="utf-8")
    sys.stdout.write(json.dumps(payload))
    sys.exit(0)

if "--list-bundles" in sys.argv:
    m = mode_for("list")
    if m != "ok":
        fail(m)
    sys.stdout.buffer.write((here / "inventory_response.json").read_bytes())
    sys.exit(0)

if "--bundle-list" in sys.argv:
    args = sys.argv[1:]
    def flag(name):
        return args[args.index(name) + 1]

    m = mode_for("sync")
    if m == "hang":
        import time
        time.sleep(120)
    if m == "cancel_after_first":
        listing = Path(flag("--bundle-list"))
        output = Path(flag("--output"))
        names = [l for l in listing.read_text(encoding="utf-8").splitlines() if l.strip()]
        if names:
            name = names[0]
            family = "name" if name.startswith("unit_chara_name_") else "serif"
            png = name.removeprefix("unit_").removesuffix(".unity3d") + ".png"
            dest = output / "a" / "unit" / family / png
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(PNG)
        emit({"schema_version": 1, "status": "cancelled", "command": "sync_bundles"}, 130)
    if m == "garbage":
        sys.stdout.write("this is not json at all\n")
        sys.exit(1)

    call = bump("sync_calls.txt")
    spec = json.loads((here / "sync_spec.json").read_text(encoding="utf-8"))
    listing = Path(flag("--bundle-list"))
    output = Path(flag("--output"))
    names = [l for l in listing.read_text(encoding="utf-8").splitlines() if l.strip()]

    effective = dict(EFFECTIVE)
    effective.update(spec.get("effective_settings", {}))
    report_dir = Path("Z:/definitely/not/the/output") if spec.get("bad_output_dir") else output

    rows = []
    auto = spec.get("auto_rows", True)
    templates = spec.get("rows", [])
    for name in names:
        if not auto and not any(o.get("name") == name for o in templates):
            continue
        family = "name" if name.startswith("unit_chara_name_") else "serif"
        png = name.removeprefix("unit_").removesuffix(".unity3d") + ".png"
        rel = "a/unit/%s/%s" % (family, png)
        row = {
            "name": name,
            "manifest": "unit2_assetmanifest",
            "kind": "asset_bundle",
            "error": None,
            "integrity_checks": {"passed": True},
            "download_status": "downloaded",
            "conversion_status": "written",
            "output_paths": [rel],
        }
        for override in templates:
            if override.get("name") == name:
                row.update(override)
        retry_first = spec.get("retryable_first")
        if retry_first == name and call == 1:
            row["error"] = {
                "stage": "conversion",
                "cause_code": "conversion_failed",
                "retryable": True,
                "message": "simulated conversion failure",
            }
            row["conversion_status"] = "failed"
            row["output_paths"] = []
        rows.append(row)
    rows.extend(spec.get("extra_rows", []))
    if spec.get("duplicate_first") and rows:
        rows.append(dict(rows[0]))

    tamper = spec.get("tamper")
    if tamper:
        target = Path(tamper["path"])
        action = tamper.get("action", "append")
        if action == "delete" and target.exists():
            target.unlink()
        elif action == "append" and target.exists():
            with target.open("ab") as handle:
                handle.write(b"tampered")

    write_mode = spec.get("write", "all")
    for row in rows:
        if row.get("error") or write_mode == "none":
            continue
        for rel in row.get("output_paths", []):
            dest = output / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(PNG)

    status = spec.get("status", "ok")
    complete = spec.get("complete", status == "ok")
    match_count = spec.get("match_count", len(rows))
    payload = {
        "schema_version": 1,
        "application_version": "1.0.148",
        "command": "sync_bundles",
        "status": status,
        "truth_version": spec.get("truth_version") or flag("--version"),
        "manifest_filter": "^unit2_assetmanifest$",
        "manifests_matched": spec.get("manifests_matched", ["unit2_assetmanifest"]),
        "output_dir": str(report_dir.resolve()),
        "effective_settings": effective,
        "match_count": match_count,
        "complete": complete,
        "summary": {},
        "results": rows,
        "warnings": spec.get("warnings", []),
        "error": spec.get("error"),
    }
    code = 0 if status == "ok" else (130 if status == "cancelled" else 1)
    emit(payload, code)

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


def update_payload(root: Path, *, status: str = "updated", remote: str = VERSION,
                   active: str = VERSION, provider: str = "official_cdb",
                   db_path: Path | None = None, warnings: list[str] | None = None) -> dict:
    return {
        "schema_version": 1,
        "application_version": APP_VERSION,
        "status": status,
        "updated": status != "up_to_date",
        "provider": provider,
        "db_path": str((db_path or root / "master.db").resolve()),
        "previous_truth_version": "10071000",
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


def bundle_png(bundle: str) -> str:
    return bundle.removeprefix("unit_").removesuffix(".unity3d") + ".png"


def bundle_family(bundle: str) -> str:
    return "name" if bundle.startswith("unit_chara_name_") else "serif"


FULL_BUNDLES = [
    "unit_chara_name_1001.unity3d",
    "unit_chara_name_1002.unity3d",
    "unit_chara_serif_100101.unity3d",
    "unit_chara_serif_100101_01.unity3d",
]
FULL_PNGS = {b: bundle_png(b) for b in FULL_BUNDLES}
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
    "+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


class JpSyncFixture(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.kroot = self.root / "kyouka"
        self.kroot.mkdir()
        (self.kroot / "kyouka_asset_explorer.py").write_text(STUB_SYNC_LAUNCHER, encoding="utf-8")
        self.db = self.kroot / "master.db"
        self.db.write_bytes(b"SQLite format 3\x00" + b"\x00" * 64)
        self.jp = self.root / "jptex"
        for family in ("name", "serif"):
            (self.jp / "a" / "unit" / family).mkdir(parents=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write_json(self, name: str, payload: dict | str) -> None:
        path = self.kroot / name
        if isinstance(payload, str):
            path.write_text(payload, encoding="utf-8")
        else:
            path.write_text(json.dumps(payload), encoding="utf-8")

    def png_path(self, bundle: str) -> Path:
        return self.jp / "a" / "unit" / bundle_family(bundle) / bundle_png(bundle)

    def write_png(self, bundle: str, data: bytes = TINY_PNG) -> Path:
        path = self.png_path(bundle)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def respond_ok(self, *, bundles=None, present=None, spec=None, **kw) -> None:
        names = FULL_BUNDLES if bundles is None else bundles
        present = set(FULL_BUNDLES) if present is None else set(present)
        self.write_json("check_db_response.json", check_db_payload(self.kroot, **kw))
        self.write_json("inventory_response.json", inventory_payload(VERSION, names))
        self.write_json("sync_spec.json", spec or {"auto_rows": True})
        for bundle in present:
            if bundle in names:
                self.write_png(bundle)

    def config(self, *, pin: int | None = None, kyouka_root: Path | None = None,
               jp_path: Path | None = None, db_path: Path | None = None) -> QuriaConfig:
        kroot = kyouka_root or self.kroot
        if pin is not None:
            (kroot / "kyouka_config.json").write_text(json.dumps({"version": pin}), encoding="utf-8")
        return QuriaConfig(
            kyouka_sync=KyoukaSyncConfig(
                root=str(kroot), python=sys.executable, python_args=[]
            ),
            sources=SourcesConfig(
                master_db=SourceSpec(local_path=str(db_path or self.db), prefer="local_only"),
                jp_textures=SourceSpec(local_path=str(jp_path or self.jp), prefer="local_only"),
            ),
        )

    def gaps(self, bundles=None, present=None) -> list[str]:
        names = FULL_BUNDLES if bundles is None else bundles
        present = set(FULL_BUNDLES) if present is None else set(present)
        return [b for b in names if b not in present]


class TestJpSyncHappyPath(JpSyncFixture):
    def test_missing_png_is_extracted_and_second_run_is_noop(self) -> None:
        self.respond_ok(present=[b for b in FULL_BUNDLES if b != "unit_chara_serif_100101_01.unity3d"])
        result = sync_jp(self.config())
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.added, ["unit_chara_serif_100101_01.unity3d"])
        self.assertTrue(self.png_path("unit_chara_serif_100101_01.unity3d").is_file())

        again = sync_jp(self.config())
        self.assertEqual(again.status, "ok")
        self.assertEqual(again.added, [])
        self.assertEqual(again.failed, {})

    def test_complete_inventory_is_noop(self) -> None:
        self.respond_ok()
        result = sync_jp(self.config())
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.coverage, "complete")
        self.assertEqual(result.added, [])
        self.assertEqual((self.kroot / "sync_calls.txt").exists(), False)

    def test_unrelated_files_are_untouched(self) -> None:
        self.respond_ok(present=[b for b in FULL_BUNDLES if b != "unit_chara_name_1002.unity3d"])
        watcher = self.write_png("unit_chara_serif_100101.unity3d", b"sentinel")
        # sentinel is not a valid PNG but sync must not touch present files.
        config_before = (self.kroot / "kyouka_config.json")
        if not config_before.exists():
            config_before.write_text("{}", encoding="utf-8")
        digests = {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [watcher, self.db, config_before]
        }
        result = sync_jp(self.config())
        self.assertEqual(result.status, "ok")
        for path, digest in digests.items():
            self.assertEqual(hashlib.sha256(Path(path).read_bytes()).hexdigest(), digest, path)


class TestJpSyncRepair(JpSyncFixture):
    def test_corrupt_png_is_untouched_without_repair_flag(self) -> None:
        self.respond_ok()
        target = self.write_png("unit_chara_serif_100101_01.unity3d", b"\x89PNG\r\n\x1a\n" + b"bad" * 50)
        result = sync_jp(self.config())
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.repaired, [])
        self.assertEqual(target.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        self.assertIn(b"bad", target.read_bytes())

    def test_corrupt_png_is_replaced_with_repair_flag(self) -> None:
        self.respond_ok()
        target = self.write_png("unit_chara_serif_100101_01.unity3d", b"\x89PNG\r\n\x1a\n" + b"bad" * 50)
        result = sync_jp(self.config(), [target])
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.repaired, ["unit_chara_serif_100101_01.unity3d"])
        self.assertNotIn(b"bad", target.read_bytes())

    def test_healthy_png_repair_is_noop(self) -> None:
        self.respond_ok()
        target = self.write_png("unit_chara_name_1001.unity3d")
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        result = sync_jp(self.config(), [target])
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.repaired, [])
        self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(), digest)

    def test_repair_rejects_paths_outside_canonical_inventory(self) -> None:
        self.respond_ok()
        outside = self.root / "elsewhere.png"
        outside.write_bytes(TINY_PNG)
        for bad in (outside, self.kroot / "master.db", self.jp / "a" / "unit" / "serif" / "nope.png"):
            with self.subTest(path=str(bad)):
                result = sync_jp(self.config(), [bad])
                self.assertEqual(result.status, "error")
                self.assertTrue(any("repair target" in w for w in result.warnings))

    def test_repair_aborts_when_destination_changes_during_extraction(self) -> None:
        self.respond_ok()
        target = self.write_png("unit_chara_serif_100101_01.unity3d", b"corrupt")
        self.write_json("sync_spec.json", {
            "auto_rows": True,
            "tamper": {"path": str(target.resolve()), "action": "append"},
        })
        result = sync_jp(self.config(), [target])
        self.assertEqual(result.status, "partial")
        self.assertIn("unit_chara_serif_100101_01.unity3d", result.failed)
        self.assertTrue(any("changed during extraction" in v for v in result.failed.values()))

    def test_repair_records_failure_when_destination_disappears(self) -> None:
        self.respond_ok()
        target = self.write_png("unit_chara_serif_100101_01.unity3d", b"corrupt")
        self.write_json("sync_spec.json", {
            "auto_rows": True,
            "tamper": {"path": str(target.resolve()), "action": "delete"},
        })
        result = sync_jp(self.config(), [target])
        self.assertEqual(result.status, "partial")
        self.assertIn("unit_chara_serif_100101_01.unity3d", result.failed)


class TestJpSyncPreflight(JpSyncFixture):
    def test_version_pin_blocks_sync(self) -> None:
        self.respond_ok()
        result = sync_jp(self.config(pin=7))
        self.assertEqual(result.status, "error")
        self.assertTrue(any("version pin" in w for w in result.warnings))

    def test_incompatible_kyouka_settings_block_sync(self) -> None:
        cases = {
            "flatten": {"flatten_extracted_output": True},
            "prefix": {"prefix_extracted_filenames": True},
            "no_png": {"convert_images": False},
            "webp": {"image_format": ".webp"},
            "strict_cache": {"skip_unindexed_content_bundles": True},
        }
        for label, override in cases.items():
            with self.subTest(case=label):
                (self.kroot / "kyouka_config.json").write_text(json.dumps(override), encoding="utf-8")
                result = sync_jp(self.config())
                self.assertEqual(result.status, "error")
                self.assertTrue(any("kyouka_config" in w for w in result.warnings), result.warnings)
                (self.kroot / "kyouka_config.json").unlink()

    def test_old_kyouka_application_version_blocked(self) -> None:
        self.respond_ok(app="1.0.147")
        result = sync_jp(self.config())
        self.assertEqual(result.status, "error")
        self.assertTrue(any("1.0.148 or newer" in w for w in result.warnings))

    def test_offline_fallback_blocked(self) -> None:
        self.respond_ok(status="offline_fallback", remote=None)
        result = sync_jp(self.config())
        self.assertEqual(result.status, "error")
        self.assertTrue(any("JP service unavailable" in w for w in result.warnings))

    def test_ambiguous_update_available_with_warnings_blocked(self) -> None:
        self.respond_ok(
            status="update_available",
            remote="10073000",
            active=VERSION,
            warnings=["CDN unreachable; using cached index"],
        )
        result = sync_jp(self.config())
        self.assertEqual(result.status, "error")
        self.assertTrue(any("Cannot confirm latest JP version" in w for w in result.warnings))

    def test_mismatched_db_path_blocked(self) -> None:
        other = self.root / "other.db"
        other.write_bytes(b"SQLite format 3\x00")
        self.respond_ok(db_path=other)
        result = sync_jp(self.config())
        self.assertEqual(result.status, "error")
        self.assertTrue(any("different Master DB paths" in w for w in result.warnings))
        self.assertEqual(result.kyouka_db_path, str(other.resolve()))

    def test_empty_inventory_blocked(self) -> None:
        self.respond_ok(bundles=[], present=[])
        result = sync_jp(self.config())
        self.assertEqual(result.status, "error")
        self.assertTrue(any("Empty JP inventory" in w for w in result.warnings))

    def test_inventory_mismatch_blocked(self) -> None:
        self.respond_ok()
        payload = inventory_payload(VERSION, FULL_BUNDLES)
        payload["count"] = 999
        self.write_json("inventory_response.json", payload)
        result = sync_jp(self.config())
        self.assertEqual(result.status, "error")
        self.assertTrue(result.warnings)


class TestJpSyncDbUpdate(JpSyncFixture):
    def respond_update_available(self, **kw) -> None:
        self.respond_ok(
            status="update_available",
            remote=VERSION,
            active="10071000",
            **kw,
        )
        self.write_json(
            "update_response.json",
            update_payload(self.kroot, remote=VERSION),
        )

    def test_successful_update_reprobes_and_completes(self) -> None:
        self.respond_update_available(present=[b for b in FULL_BUNDLES if b != "unit_chara_name_1001.unity3d"])
        result = sync_jp(self.config())
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.db_status, "up_to_date")
        self.assertEqual(result.active_version, VERSION)
        self.assertEqual(result.added, ["unit_chara_name_1001.unity3d"])
        # check-only probe ran before and after the update.
        self.assertEqual((self.kroot / "probe_count.txt").read_text(), "2")

    def test_failed_update_is_reprobed(self) -> None:
        self.respond_update_available()
        (self.kroot / "stub_mode_update.txt").write_text("errjson", encoding="utf-8")
        result = sync_jp(self.config())
        self.assertEqual(result.status, "error")
        self.assertTrue(any("update-master-db" in w for w in result.warnings))
        # The finally-block re-probe still ran and saw the unchanged check payload.
        self.assertEqual(result.db_status, "update_available")
        self.assertEqual((self.kroot / "probe_count.txt").read_text(), "2")

    def test_update_with_wrong_provider_rejected(self) -> None:
        self.respond_update_available()
        self.write_json(
            "update_response.json",
            update_payload(self.kroot, provider="robo_ninon"),
        )
        result = sync_jp(self.config())
        self.assertEqual(result.status, "error")
        self.assertTrue(any("Unexpected DB update result" in w for w in result.warnings))

    def test_update_with_stale_truth_version_rejected(self) -> None:
        self.respond_update_available()
        self.write_json(
            "update_response.json",
            update_payload(self.kroot, remote="99999999"),
        )
        result = sync_jp(self.config())
        self.assertEqual(result.status, "error")

    def test_shared_readers_block_exclusive_replacement(self) -> None:
        self.respond_update_available()
        lock_a = source_lock(self.db, shared=True)
        lock_b = source_lock(self.db, shared=True)
        try:
            result = sync_jp(self.config())
        finally:
            lock_a.close()
            lock_b.close()
        self.assertEqual(result.status, "error")
        self.assertTrue(any("Cannot lock" in w for w in result.warnings))
        # Locks released: a retry reaches the update path.
        self.write_json(
            "update_response.json",
            update_payload(self.kroot, remote=VERSION),
        )
        # check-only still reports update_available; update now succeeds.
        retry = sync_jp(self.config())
        self.assertEqual(retry.status, "ok")

    def test_concurrent_sync_rejected_by_kyouka_lock(self) -> None:
        self.respond_ok(present=[b for b in FULL_BUNDLES if b != "unit_chara_name_1002.unity3d"])
        with source_lock(self.kroot.resolve(), scope="kyouka"):
            result = sync_jp(self.config())
        self.assertEqual(result.status, "error")
        self.assertTrue(any("Cannot lock" in w for w in result.warnings))
        # After release the same sync succeeds.
        self.assertEqual(sync_jp(self.config()).status, "ok")


class TestJpSyncExtraction(JpSyncFixture):
    def test_transport_error_is_partial_not_fatal(self) -> None:
        self.respond_ok(present=[b for b in FULL_BUNDLES if b != "unit_chara_name_1002.unity3d"])
        self.write_json("sync_spec.json", {
            "auto_rows": True,
            "rows": [{
                "name": "unit_chara_name_1002.unity3d",
                "error": {
                    "stage": "download",
                    "cause_code": "transport_error",
                    "retryable": True,
                    "message": "connection reset",
                },
                "download_status": "failed",
                "conversion_status": "skipped",
                "output_paths": [],
            }],
        })
        result = sync_jp(self.config())
        self.assertEqual(result.status, "partial")
        self.assertIn("unit_chara_name_1002.unity3d", result.failed)
        self.assertIn("connectivity", result.failed["unit_chara_name_1002.unity3d"])
        self.assertEqual(result.coverage, "missing")

    def test_retryable_conversion_failure_is_retried_once(self) -> None:
        self.respond_ok(present=[b for b in FULL_BUNDLES if b != "unit_chara_serif_100101_01.unity3d"])
        self.write_json("sync_spec.json", {
            "auto_rows": True,
            "retryable_first": "unit_chara_serif_100101_01.unity3d",
        })
        result = sync_jp(self.config())
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.failed, {})
        self.assertEqual(result.added, ["unit_chara_serif_100101_01.unity3d"])
        # First call failed, recursive retry call succeeded.
        self.assertEqual((self.kroot / "sync_calls.txt").read_text(), "2")

    def test_duplicate_result_row_rejected(self) -> None:
        self.respond_ok(present=[b for b in FULL_BUNDLES if b != "unit_chara_name_1001.unity3d"])
        self.write_json("sync_spec.json", {"auto_rows": True, "duplicate_first": True})
        result = sync_jp(self.config())
        self.assertEqual(result.status, "error")
        self.assertTrue(any("duplicate" in w for w in result.warnings))

    def test_wrong_output_dir_rejected(self) -> None:
        self.respond_ok(present=[b for b in FULL_BUNDLES if b != "unit_chara_name_1001.unity3d"])
        self.write_json("sync_spec.json", {"auto_rows": True, "bad_output_dir": True})
        result = sync_jp(self.config())
        self.assertEqual(result.status, "error")
        self.assertTrue(any("output directory" in w for w in result.warnings))

    def test_wrong_effective_settings_rejected(self) -> None:
        self.respond_ok(present=[b for b in FULL_BUNDLES if b != "unit_chara_name_1001.unity3d"])
        self.write_json("sync_spec.json", {
            "auto_rows": True,
            "effective_settings": {"flatten_extracted_output": True},
        })
        result = sync_jp(self.config())
        self.assertEqual(result.status, "error")
        self.assertTrue(any("conversion settings" in w for w in result.warnings))

    def test_missing_result_row_reported_as_failed(self) -> None:
        bundles = ["unit_chara_name_1001.unity3d", "unit_chara_name_1002.unity3d"]
        self.respond_ok(bundles=bundles, present=[])
        # auto_rows False: only the templated row is emitted; name_1002 has no result.
        self.write_json("sync_spec.json", {
            "auto_rows": False,
            "rows": [{
                "name": "unit_chara_name_1001.unity3d",
                "manifest": "unit2_assetmanifest",
                "kind": "asset_bundle",
                "error": None,
                "integrity_checks": {"passed": True},
                "download_status": "downloaded",
                "conversion_status": "written",
                "output_paths": ["a/unit/name/chara_name_1001.png"],
            }],
        })
        result = sync_jp(self.config())
        self.assertEqual(result.status, "partial")
        self.assertIn("unit_chara_name_1002.unity3d", result.failed)
        self.assertIn("No result", result.failed["unit_chara_name_1002.unity3d"])

    def test_cancelled_sync_reports_cancelled(self) -> None:
        self.respond_ok(present=[b for b in FULL_BUNDLES if b != "unit_chara_name_1001.unity3d"])
        (self.kroot / "stub_mode_sync.txt").write_text("cancel_after_first", encoding="utf-8")
        result = sync_jp(self.config())
        self.assertEqual(result.status, "cancelled")
        # The partial direct write remains on disk for resume.
        self.assertTrue(self.png_path("unit_chara_name_1001.unity3d").is_file())
        (self.kroot / "stub_mode_sync.txt").unlink()
        resumed = sync_jp(self.config())
        self.assertEqual(resumed.status, "ok")
        self.assertEqual(resumed.added, [])

    def test_keyboard_interrupt_reports_cancelled(self) -> None:
        self.respond_ok(present=[b for b in FULL_BUNDLES if b != "unit_chara_name_1001.unity3d"])
        with patch(
            "quria.core.kyouka.subprocess.run",
            side_effect=KeyboardInterrupt,
        ):
            result = sync_jp(self.config())
        self.assertEqual(result.status, "cancelled")

    def test_malformed_kyouka_json_is_sanitized_error(self) -> None:
        self.respond_ok(present=[b for b in FULL_BUNDLES if b != "unit_chara_name_1001.unity3d"])
        (self.kroot / "stub_mode_sync.txt").write_text("garbage", encoding="utf-8")
        result = sync_jp(self.config())
        self.assertEqual(result.status, "error")
        self.assertTrue(any("Invalid Kyouka JSON" in w for w in result.warnings))

    def test_bundle_selection_limit_enforced(self) -> None:
        names = [f"unit_chara_name_{1000 + i}.unity3d" for i in range(10001)]
        self.respond_ok(bundles=names, present=[])
        result = sync_jp(self.config())
        self.assertEqual(result.status, "error")
        self.assertTrue(any("10,000" in w for w in result.warnings))

    def test_policy_skip_in_kyouka_config_rejected(self) -> None:
        self.respond_ok()
        (self.kroot / "kyouka_config.json").write_text(
            json.dumps({"skip_unindexed_content_bundles": True}), encoding="utf-8"
        )
        result = sync_jp(self.config())
        self.assertEqual(result.status, "error")


class TestJpSyncCli(JpSyncFixture):
    def write_config_file(self) -> Path:
        path = self.root / "config.json"
        path.write_text(json.dumps({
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
        return path

    def test_cli_text_and_json_and_exit_codes(self) -> None:
        self.respond_ok(present=[b for b in FULL_BUNDLES if b != "unit_chara_serif_100101_01.unity3d"])
        cfg = self.write_config_file()

        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = cli_main(["jp", "sync", "--config", str(cfg)])
        self.assertEqual(rc, 0)
        text = out.getvalue()
        self.assertIn("Sync: ok", text)
        self.assertIn("Added: 1", text)

        # Force a fresh gap so the JSON run also reports an addition.
        self.png_path("unit_chara_name_1002.unity3d").unlink()
        out = io.StringIO()
        with redirect_stdout(out):
            rc = cli_main(["jp", "sync", "--config", str(cfg), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["added"], ["unit_chara_name_1002.unity3d"])

        # Missing coverage is still status ok for sync (exit 0) when nothing failed.
        out = io.StringIO()
        with redirect_stdout(out):
            rc = cli_main(["jp", "sync", "--config", str(cfg)])
        self.assertEqual(rc, 0)

        # Cancelled -> exit 130.
        (self.kroot / "stub_mode_sync.txt").write_text("cancel_after_first", encoding="utf-8")
        # Force a gap so extraction runs.
        self.png_path("unit_chara_name_1002.unity3d").unlink()
        out = io.StringIO()
        with redirect_stdout(out):
            rc = cli_main(["jp", "sync", "--config", str(cfg), "--json"])
        self.assertEqual(rc, 130)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["status"], "cancelled")
        (self.kroot / "stub_mode_sync.txt").unlink()

        # Error -> exit 1.
        bad = self.root / "bad.json"
        bad.write_text(json.dumps({"schema_version": 1}), encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out):
            rc = cli_main(["jp", "sync", "--config", str(bad), "--json"])
        self.assertEqual(rc, 1)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["status"], "error")

    def test_cli_repair_flag_round_trip(self) -> None:
        self.respond_ok()
        target = self.write_png("unit_chara_serif_100101_01.unity3d", b"corrupt")
        cfg = self.write_config_file()
        out = io.StringIO()
        with redirect_stdout(out):
            rc = cli_main([
                "jp", "sync", "--config", str(cfg), "--json",
                "--repair", str(target),
            ])
        self.assertEqual(rc, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["repaired"], ["unit_chara_serif_100101_01.unity3d"])


class TestConfigRoundTrip(JpSyncFixture):
    def test_kyouka_sync_and_sources_survive_save_load(self) -> None:
        raw = {
            "schema_version": 1,
            "active_module": "serif",
            "kyouka_sync": {
                "root": "D:/kyouka install",
                "python": "py",
                "python_args": ["-3.12", "-X", "utf8"],
            },
            "sources": {
                "master_db": {"local_path": "D:/db/master.db", "prefer": "local_only"},
                "jp_textures": {"local_path": "D:/cdn", "prefer": "local_only"},
            },
            "outputs": {"active_en_dir": "D:/en", "work_dir": "_work/x"},
            "options": {"pad_canvas": False, "reference_mode": "reference"},
        }
        config = config_from_dict(raw)
        payload = config.to_dict()
        self.assertEqual(payload["kyouka_sync"]["root"], "D:/kyouka install")
        self.assertEqual(payload["kyouka_sync"]["python_args"], ["-3.12", "-X", "utf8"])

        target = self.root / "roundtrip.json"
        save_config(config, target)
        loaded = load_config(target)
        self.assertEqual(loaded.kyouka_sync.root, "D:/kyouka install")
        self.assertEqual(loaded.kyouka_sync.python, "py")
        self.assertEqual(loaded.kyouka_sync.python_args, ["-3.12", "-X", "utf8"])
        self.assertEqual(loaded.sources.master_db.local_path, "D:/db/master.db")
        self.assertEqual(loaded.sources.jp_textures.local_path, "D:/cdn")
        self.assertEqual(loaded.to_dict(), payload)

    def test_default_config_has_empty_kyouka_sync(self) -> None:
        config = config_from_dict({"schema_version": 1})
        self.assertEqual(config.kyouka_sync.root, "")
        self.assertEqual(config.kyouka_sync.python_args, ["-3.12"])


if __name__ == "__main__":
    unittest.main()
