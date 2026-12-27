"""Check the installed JP database and texture coverage without changing files."""

from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .config import QuriaConfig, SourceSpec
from .kyouka import CheckError, Kyouka
from .name_paths import NAME_RE, SERIF_RE

_PATTERNS = {"name": NAME_RE, "serif": SERIF_RE}


@dataclass
class JPCheck:
    db_status: str = "unknown"
    active_version: str | None = None
    remote_version: str | None = None
    kyouka_version: str | None = None
    coverage: str = "unknown"
    missing: dict[str, list[str]] = field(default_factory=dict)
    unresolved: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # Only a validated mismatch is actionable. Never use it to redirect a sync.
    kyouka_db_path: str | None = None


def _source(config: QuriaConfig, spec: SourceSpec, label: str) -> Path:
    prefer = spec.normalized_prefer()
    path = spec.resolved_local_path(config.base_dir)
    if path is None or prefer == "cdn_only" or (prefer == "cdn_then_local" and spec.cdn_url):
        raise CheckError(f"Configure a local {label} source for JP checks.")
    return path


def _raise_scan_error(error: OSError) -> None:
    raise error


def _filenames(folder: Path, pattern: re.Pattern) -> set[str]:
    if not folder.exists():
        return set()
    if not folder.is_dir():
        raise CheckError(f"Expected a JP directory at {folder}")
    return {
        name.casefold()
        for parent, _, files in os.walk(folder, onerror=_raise_scan_error)
        for name in files
        if pattern.fullmatch(name) and (Path(parent) / name).is_file()
    }


def _compare(config: QuriaConfig, names: list[str], report: JPCheck) -> dict[str, dict[str, str]]:
    report.unresolved.clear()
    expected: dict[str, dict[str, str]] = {family: {} for family in _PATTERNS}
    for bundle, count in Counter(names).items():
        family = "name" if bundle.startswith("unit_chara_name_") else "serif"
        png = bundle.removeprefix("unit_").removesuffix(".unity3d") + ".png"
        if count != 1 or not bundle.endswith(".unity3d") or not _PATTERNS[family].fullmatch(png):
            report.unresolved.append(bundle)
            continue
        expected[family][png] = bundle

    missing = {}
    for family, pattern in _PATTERNS.items():
        folder = _source(config, config.jp_source_for(family), family)
        present = _filenames(folder, pattern)
        missing[family] = sorted(expected[family][png] for png in expected[family].keys() - present)
    report.missing = missing
    if any(missing.values()):
        report.coverage = "missing"
    elif report.unresolved or not names:
        report.coverage = "unverified"
    else:
        report.coverage = "complete"
    return expected


def _version(value: object) -> str | None:
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]*", value):
        return value
    return None


def require_texture_cli(app: object) -> None:
    if (not isinstance(app, str) or not re.fullmatch(r"\d+\.\d+\.\d+", app)
            or tuple(map(int, app.split("."))) < (1, 0, 148)):
        raise CheckError("Texture coverage requires Kyouka 1.0.148 or newer.")


def check_target(config: QuriaConfig, db: dict, report: JPCheck | None = None) -> Path:
    if report is not None:
        report.kyouka_db_path = None
    target = _source(config, config.sources.master_db, "Master DB")
    raw = db.get("db_path")
    if not isinstance(raw, str) or not Path(raw).is_absolute() or "\0" in raw:
        raise CheckError("Kyouka did not report an absolute Master DB path.")
    reported = Path(raw).resolve()
    if reported != target:
        if report is not None:
            report.kyouka_db_path = raw
        raise CheckError(f"Kyouka and Quria target different Master DB paths.\nKyouka: {raw}\nQuria: {target}")
    return target


class JPChecker:
    """Reuse the last complete inventory in memory across checks of the same version."""

    def __init__(self) -> None:
        self._inventory: dict[tuple[Path, str], list[str]] = {}

    def check(self, config: QuriaConfig) -> JPCheck:
        report = JPCheck()
        try:
            self._check(config, report)
        except (CheckError, OSError, ValueError, TypeError, RuntimeError) as exc:
            report.warnings.append(str(exc))
        return report

    def _check(self, config: QuriaConfig, report: JPCheck) -> None:
        client = Kyouka(config)
        pin = client.version_pin()
        db = client.check_db()
        app = db.get("application_version")
        report.kyouka_version = app if isinstance(app, str) else None
        # Kyouka also reports update_available for an offline local rebuild.
        warnings = db.get("warnings")
        uncertain = db["status"] == "update_available" and bool(warnings)
        offline = db["status"] == "offline_fallback" or (
            uncertain and isinstance(warnings, list)
            and any("could not be checked" in str(w) or "unreachable" in str(w) for w in warnings)
        )
        if pin:
            report.warnings.append(f"Kyouka is pinned to {pin}. Latest JP version unknown.")
        elif offline:
            report.warnings.append("JP service unavailable. Using local data.")
        elif uncertain:
            report.warnings.append(f"Unconfirmed remote version. Kyouka warnings: {warnings}")
        else:
            report.remote_version = _version(db.get("truth_version"))
            if report.remote_version is None:
                raise CheckError("Invalid remote TruthVersion.")

        target = check_target(config, db, report)
        if not target.is_file():
            report.db_status = "missing"
            raise CheckError("No installed Master DB. Texture coverage unknown.")
        active = _version(db.get("previous_truth_version"))
        if active is None:
            raise CheckError("Installed DB has no recorded TruthVersion.")
        report.active_version = active
        if db["status"] == "up_to_date" and not pin and report.remote_version != active:
            raise CheckError("Inconsistent Master DB versions.")
        report.db_status = "pinned" if pin else db["status"]
        require_texture_cli(app)

        root = _source(config, config.sources.jp_textures, "JP textures")
        if config.sources.jp_textures.cdn_url and not root.is_dir() and config.sources.jp_textures.normalized_prefer() != "local_only":
            raise CheckError("JP folder unavailable. A CDN fallback cannot be checked locally.")
        key = (client.root, active)
        if offline and key not in self._inventory:
            raise CheckError("No confirmed inventory for this offline version.")
        if key not in self._inventory:
            self._inventory = {key: client.inventory(active)}
        names = self._inventory[key]
        if not names:
            raise CheckError("No JP bundles matched. Check the manifest and selected version.")
        _compare(config, names, report)
