"""Explicit JP source synchronization. Only named repairs may replace existing PNGs."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from .config import QuriaConfig
from .database import source_lock
from .jp_check import (
    JPCheck,
    _compare,
    _source,
    _version,
    check_target,
    require_texture_cli,
)
from .kyouka import CheckError, Kyouka, error_message


@dataclass
class JPSync(JPCheck):
    status: str = "error"
    added: list[str] = field(default_factory=list)
    repaired: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)


def _settings(client: Kyouka) -> None:
    data = client.settings()
    if int(data.get("version") or 0):
        raise CheckError("Remove Kyouka's version pin before syncing the latest JP sources.")
    if (data.get("convert_images", True) is not True
            or str(data.get("image_format") or ".png").lower() not in ("png", ".png")
            or data.get("flatten_extracted_output", False) is not False
            or data.get("prefix_extracted_filenames", False) is not False
            or data.get("skip_unindexed_content_bundles", False)):
        raise CheckError("Check kyouka_config.json: enable PNG images and disable flattening, "
                         "filename prefixes and strict cache-only filtering.")


def _probe(client: Kyouka, config: QuriaConfig, result: JPSync) -> Path:
    result.db_status = "unknown"
    result.active_version = result.remote_version = None
    db = client.check_db()
    target = check_target(config, db, result)
    require_texture_cli(db.get("application_version"))
    result.kyouka_version = db["application_version"]
    result.db_status = db["status"]
    if target.is_file():
        result.active_version = _version(db.get("previous_truth_version"))
    if db["status"] == "offline_fallback":
        raise CheckError("JP service unavailable. Check connectivity and resume with jp sync.")
    # An offline local rebuild also uses update_available. Require an unambiguous probe.
    if db.get("warnings") != []:
        raise CheckError(f"Cannot confirm latest JP version. Check connectivity and Kyouka warnings: {db.get('warnings')}")
    result.remote_version = _version(db.get("truth_version"))
    if not result.remote_version:
        raise CheckError("Missing remote TruthVersion.")
    if result.active_version and int(result.active_version) > int(result.remote_version):
        raise CheckError("Remote TruthVersion is older than the installed version.")
    if db["status"] == "up_to_date" and result.active_version != result.remote_version:
        raise CheckError("Missing DB or inconsistent installed TruthVersion.")
    return target


def _ensure_db(client: Kyouka, config: QuriaConfig, result: JPSync) -> str:
    target = _probe(client, config, result)
    if result.db_status == "update_available":
        version = result.remote_version
        with source_lock(target):
            _settings(client)
            try:
                applied = client.update_db()
                if (check_target(config, applied, result) != target or applied.get("provider") != "official_cdb"
                        or applied.get("status") not in ("updated", "rebuilt_local", "up_to_date")
                        or applied.get("updated") is not (applied["status"] != "up_to_date")
                        or applied.get("truth_version") != version or applied.get("warnings")):
                    raise CheckError("Unexpected DB update result. Check installed version before resuming.")
            finally:
                # Kyouka may have replaced the file even when its process failed.
                try:
                    _probe(client, config, result)
                except (OSError, ValueError, TypeError, RuntimeError) as exc:
                    result.warnings.append(f"Post-update check failed: {exc}")
                    result.db_status = "unknown"
        if result.db_status != "up_to_date" or result.active_version != version:
            raise CheckError("Cannot confirm the applied Master DB version.")
    if not result.active_version:
        raise CheckError("No active Master DB.")
    return result.active_version


def valid_png(path: Path) -> bool:
    """Check a suspected PNG. Propagate access failures separately from decode failures."""
    # Separate filesystem errors from decoding errors before classifying corruption.
    from io import BytesIO

    payload = path.read_bytes()
    try:
        with Image.open(BytesIO(payload)) as image:
            if image.format != "PNG":
                return False
            image.verify()
        with Image.open(BytesIO(payload)) as image:
            image.load()
    except (OSError, ValueError, SyntaxError, EOFError):
        return False
    return True


def _targets(root: Path, expected: dict[str, dict[str, str]]) -> dict[str, Path]:
    return {bundle: root / "a" / "unit" / family / png
            for family, files in expected.items() for png, bundle in files.items()}


_FileSignature = tuple[int, int, int, int, int, int]


def _stat_signature(st: os.stat_result) -> _FileSignature:
    # st_atime is excluded: reading the file for validation legitimately updates it.
    return (st.st_mode, st.st_ino, st.st_dev, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _repair_targets(paths: list[Path], targets: dict[str, Path]) -> dict[str, _FileSignature]:
    by_path = {path: name for name, path in targets.items()}
    repairs = {}
    for path in paths:
        name = by_path.get(path.absolute())
        if not name or path.resolve() != targets[name]:
            raise CheckError(f"Expected a canonical JP PNG in the active inventory: {path}")
        before = path.stat()
        if not valid_png(path):
            repairs[name] = _stat_signature(before)
    return repairs


_EFFECTIVE = {
    "mode": "skip", "enable_convert": True, "convert_images": True, "image_format": ".png",
    "flatten_extracted_output": False, "prefix_extracted_filenames": False,
    "content_profile": "images", "delete_raw_after_convert": False,
}


def _results(data: dict, root: Path, version: str, names: list[str], result: JPSync) -> dict:
    settings = data.get("effective_settings")
    rows = data.get("results")
    message = error_message(data.get("error"))
    if message:
        result.warnings.append(message)
    if data.get("status") in ("error", "partial", "no_matches") and not rows:
        raise CheckError("No bundle results. Check connectivity, selection and TruthVersion.")
    output = data.get("output_dir")
    if (data.get("command") != "sync_bundles" or data.get("truth_version") != version
            or not isinstance(output, str) or not Path(output).is_absolute() or Path(output).resolve() != root
            or data.get("manifests_matched") != ["unit2_assetmanifest"]
            or not isinstance(settings, dict)
            or any(type(settings.get(k)) is not type(v) or settings[k] != v for k, v in _EFFECTIVE.items())
            or not isinstance(rows, list) or data.get("match_count") != len(rows)):
        raise CheckError("Unverified Kyouka selection, version, output directory or conversion settings.")
    indexed = {}
    requested = set(names)
    for row in rows:
        if (not isinstance(row, dict) or row.get("name") not in requested or row["name"] in indexed
                or row.get("manifest") != "unit2_assetmanifest" or row.get("kind") != "asset_bundle"):
            raise CheckError("Unexpected or duplicate bundle in Kyouka output.")
        indexed[row["name"]] = row
    if data.get("status") != "ok" or data.get("complete") is not True or data.get("error"):
        if data.get("status") not in ("partial", "error") or not any(row.get("error") for row in rows):
            raise CheckError(f"Incomplete Kyouka sync ({data.get('status')}).")
    return indexed


def _issue(row: dict, relative: Path) -> str:
    if not row:
        return "No result. Check the bundle name and TruthVersion."
    error = row.get("error")
    if error:
        if isinstance(error, dict) and error.get("cause_code") == "transport_error":
            return f"Check connectivity and resume with jp sync. {error_message(error)}"
        return error_message(error) or "Kyouka bundle error"
    integrity = row.get("integrity_checks")
    if (not isinstance(integrity, dict) or "passed" not in integrity
            or (integrity["passed"] is not True and integrity["passed"] is not None)):
        return "Bundle integrity failure"
    if row.get("download_status") not in ("downloaded", "reused_cache", "skipped"):
        return f"Download status: {row.get('download_status')}"
    if row.get("conversion_status") != "written":
        return f"Conversion status: {row.get('conversion_status')}"
    paths = row.get("output_paths")
    if (not isinstance(paths, list) or relative.as_posix() not in paths
            or any(not isinstance(p, str) or Path(p).drive or p.startswith("/") or "\\" in p
                   or ".." in Path(p).parts for p in paths)):
        return "Missing expected PNG in output_paths"
    return ""


def _extract(client: Kyouka, version: str, root: Path, targets: dict[str, Path],
             names: list[str], repairs: dict[str, _FileSignature], result: JPSync,
             *, repair: bool = False, retry: bool = True) -> None:
    if not names:
        return
    selection = ("\n".join(names) + "\n").encode("utf-8")
    if len(names) > 10_000 or len(selection) > 2 * 1024 * 1024:
        raise CheckError("Bundle selection exceeds Kyouka's 10,000 entry or 2 MiB limit.")
    _settings(client)
    if not repair and any(targets[n].exists() or targets[n].resolve() != targets[n] for n in names):
        raise CheckError("A PNG appeared before extraction. Recheck JP sources.")
    retry_names = []
    with tempfile.TemporaryDirectory(prefix="quria-jp-", dir=root.parent) as temp:
        listing = Path(temp) / "bundles.txt"
        listing.write_bytes(selection)
        output = Path(temp) / "clean" if repair else root
        data = client.extract(version, listing, output)
        rows = _results(data, output, version, names, result)
        for name in names:
            dest = targets[name]
            relative = dest.relative_to(root)
            source = output / relative
            row = rows.get(name, {})
            issue = _issue(row, relative)
            if issue:
                result.failed[name] = issue
                error = row.get("error")
                if isinstance(error, dict) and error.get("stage") == "cancelled":
                    raise InterruptedError("Kyouka cancelled")
                if (retry and isinstance(error, dict) and error.get("stage") == "conversion"
                        and error.get("retryable") is True and not source.exists()):
                    retry_names.append(name)
                continue
            try:
                if source.resolve() != source or not source.is_file():
                    raise CheckError("Missing or redirected PNG")
                before = source.stat()
                if not valid_png(source):
                    if not repair:
                        repairs[name] = _stat_signature(before)
                    raise CheckError("Invalid PNG after conversion")
                if repair:
                    expected = repairs[name]
                    if dest.resolve() != dest or _stat_signature(dest.stat()) != expected:
                        raise CheckError("Repair target changed during extraction")
                    # Recheck after decoding in case another process edited the file during the read.
                    if valid_png(dest) or _stat_signature(dest.stat()) != expected:
                        raise CheckError("Repair target changed during validation")
                    os.replace(source, dest)
                    result.repaired.append(name)
                else:
                    result.added.append(name)
                result.failed.pop(name, None)
            except (OSError, ValueError) as exc:
                result.failed[name] = str(exc)
    if retry_names:
        _extract(client, version, root, targets, retry_names, repairs, result, repair=repair, retry=False)


def _check_root(config: QuriaConfig, root: Path) -> None:
    if root == root.parent or not root.parent.is_dir() or (root.exists() and not root.is_dir()):
        raise CheckError("Choose a JP datamine directory with an existing parent.")
    en = config.resolve_path(config.outputs.active_en_dir)
    if en and (root.is_relative_to(en) or en.is_relative_to(root)):
        raise CheckError("JP datamine overlaps the active EN tree.")
    if config.sources.jp_textures.cdn_url and not root.is_dir() and (
            config.sources.jp_textures.normalized_prefer() != "local_only"):
        raise CheckError("Cannot sync into a missing directory with an active CDN fallback.")
    cache = root / "a" / "unit" / "assetbundle"
    if cache.resolve() != cache or (cache.exists() and not cache.is_dir()):
        raise CheckError(f"Redirected JP bundle cache: {cache}")
    for family in ("name", "serif"):
        folder = root / "a" / "unit" / family
        if folder.resolve() != folder or (folder.exists() and not folder.is_dir()):
            raise CheckError(f"Redirected JP folder: {folder}")
        current = _source(config, config.jp_source_for(family), family)
        if current != folder and current.is_dir() and any(current.rglob(f"chara_{family}_*.png")):
            raise CheckError(f"Move existing standalone {family} files to {folder} before sync.")


def sync_jp(config: QuriaConfig, repair_paths: list[Path] | None = None) -> JPSync:
    result = JPSync()
    try:
        client = Kyouka(config)
        root = _source(config, config.sources.jp_textures, "JP textures")
        with source_lock(client.root, scope="kyouka"), source_lock(root, scope="textures"):
            _settings(client)
            _check_root(config, root)
            for path in repair_paths or []:
                if not path.is_file() or not path.resolve().is_relative_to(root):
                    raise CheckError(f"Expected an existing JP repair target under {root}: {path}")
            version = _ensure_db(client, config, result)
            names = client.inventory(version)
            if not names:
                raise CheckError("Empty JP inventory. Check the manifest and TruthVersion.")
            expected = _compare(config, names, result)
            targets = _targets(root, expected)
            repairs = _repair_targets(repair_paths or [], targets)
            gaps = [name for group in result.missing.values() for name in group]
            try:
                _extract(client, version, root, targets, gaps, repairs, result)
                _extract(client, version, root, targets, sorted(repairs), repairs, result, repair=True)
            finally:
                _compare(config, names, result)
            result.status = "partial" if result.failed or any(result.missing.values()) else "ok"
    except (KeyboardInterrupt, InterruptedError):
        result.status = "cancelled"
        result.warnings.append("Sync cancelled. Run jp sync to resume missing items.")
    except (OSError, ValueError, TypeError, RuntimeError, Image.DecompressionBombError) as exc:
        result.warnings.append(str(exc))
    return result
