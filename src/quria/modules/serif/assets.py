"""Active EN Serif texture tree scanner and filename/variant helpers."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from quria.core.guards import sha256_file
from quria.core.recolor import read_png_dimensions
from quria.modules.name.identity import sanitize_folder_name


CHARA_SERIF_RE = re.compile(r"^chara_serif_(\d+)(?:_(\d+))?\.png$", re.IGNORECASE)

VARIANT_LABELS: dict[str, str] = {
    "base": "Gacha Get",
    "01": "1★→2★",
    "02": "2★→3★",
    "03": "3★→4★",
    "04": "4★→5★",
    "05": "5★→6★",
}


@dataclass(frozen=True)
class SerifAssetInfo:
    """Metadata for a single active EN chara_serif_*.png file on disk."""

    unit_id: int
    variant: str  # "base", "01", "02", "03", "04", "05", ...
    path: Path
    relative_path: str
    width: int
    height: int
    sha256: str
    provenance: str  # Global, Manual, Re_Color, Re_Image, Root, ExcludedIncluded
    folder_hint: str
    in_excluded_dir: bool

    @property
    def identity_key(self) -> tuple[int, str]:
        return (self.unit_id, self.variant)


def parse_serif_filename(filename: str) -> Optional[tuple[int, Optional[int]]]:
    """Parse `(unit_id, variant_index)` from `chara_serif_<unit_id>[_<nn>].png`."""
    match = CHARA_SERIF_RE.match(filename)
    if not match:
        return None
    unit_id = int(match.group(1))
    variant = int(match.group(2)) if match.group(2) is not None else None
    return unit_id, variant


def format_variant_key(variant: Optional[int]) -> str:
    """Normalize an optional integer variant index into 'base' or two-digit '01'..'05'."""
    if variant is None:
        return "base"
    return f"{int(variant):02d}"


def variant_display_label(variant_key: str) -> str:
    """Return a concise human-readable label for a serif variant key."""
    return VARIANT_LABELS.get(variant_key, f"Variant _{variant_key}")


def serif_override_key(unit_id: int, variant_key: str) -> str:
    """Canonical dictionary/override key: '100101' for base, '100101_03' for _03."""
    return f"{unit_id}" if variant_key == "base" else f"{unit_id}_{variant_key}"


def scan_en_serif_tree(
    en_root: Path,
    *,
    global_subdir: str = "Global",
    manual_subdir: str = "Manual",
    recolor_subdir: str = "Re_Color",
    refit_subdir: str = "Re_Fit",
    reimage_subdir: str = "Re_Image",
    excluded_release_dirs: Iterable[str] = ("New folder", "[Dump]", "Template"),
    include_excluded: bool = False,
) -> tuple[dict[tuple[int, str], list[SerifAssetInfo]], set[tuple[int, str]], dict[str, str]]:
    """Index existing active EN Serif assets strictly by `(unit_id, variant)`.

    Supports `Global/`, read-only legacy `Crunchyroll/`,
    `Manual/`, `Re_Color/`, `Re_Fit/`, `Re_Image/`, and root manual PNGs (`Root`).
    """
    active_by_key: dict[tuple[int, str], list[SerifAssetInfo]] = defaultdict(list)
    excluded_keys: set[tuple[int, str]] = set()
    preferred_folder_map: dict[str, str] = {}

    if not en_root.exists():
        return active_by_key, excluded_keys, preferred_folder_map

    excluded_lower = {d.casefold() for d in excluded_release_dirs}
    global_lower = global_subdir.casefold()
    manual_lower = manual_subdir.casefold()
    recolor_lower = recolor_subdir.casefold()
    refit_lower = refit_subdir.casefold()
    reimage_lower = reimage_subdir.casefold()

    for ref_sub in (global_subdir, "Crunchyroll", refit_subdir, reimage_subdir):
        ref_dir = en_root / ref_sub
        if ref_dir.is_dir():
            for child in sorted(ref_dir.iterdir()):
                if child.is_dir() and child.name.casefold() != "[colab]":
                    key = child.name.casefold()
                    if key not in preferred_folder_map:
                        preferred_folder_map[key] = sanitize_folder_name(child.name)

    for png_path in sorted(en_root.rglob("*.png")):
        parsed = parse_serif_filename(png_path.name)
        if parsed is None:
            continue
        unit_id, var_int = parsed
        var_key = format_variant_key(var_int)
        ident = (unit_id, var_key)

        rel = png_path.relative_to(en_root)
        parts_lower = [p.casefold() for p in rel.parts[:-1]]
        in_excluded = any(part in excluded_lower for part in parts_lower)
        if in_excluded and not include_excluded:
            excluded_keys.add(ident)
            continue

        top_dir = rel.parts[0] if len(rel.parts) > 1 else "root"
        top_lower = top_dir.casefold()
        if top_lower == "crunchyroll":
            provenance = "Crunchyroll"
        elif top_lower == global_lower:
            provenance = "Global"
        elif top_lower in {manual_lower, "custom"}:
            provenance = "Manual"
        elif top_lower == recolor_lower:
            provenance = "Re_Color"
        elif top_lower == refit_lower:
            provenance = "Re_Fit"
        elif top_lower == reimage_lower:
            provenance = "Re_Image"
        elif in_excluded:
            provenance = "ExcludedIncluded"
        else:
            provenance = "Root" if len(rel.parts) == 1 else "Unknown"

        folder_hint = rel.parts[1] if len(rel.parts) > 2 else top_dir
        width, height = read_png_dimensions(png_path)
        info = SerifAssetInfo(
            unit_id=unit_id,
            variant=var_key,
            path=png_path,
            relative_path=rel.as_posix(),
            width=width,
            height=height,
            sha256=sha256_file(png_path),
            provenance=provenance,
            folder_hint=folder_hint,
            in_excluded_dir=in_excluded,
        )
        active_by_key[ident].append(info)

    # Sort each key's list deterministically by provenance priority
    priority = {
        "Manual": 0,
        "Global": 1,
        "Re_Fit": 2,
        "Re_Image": 3,
        "Re_Color": 4,
        "Root": 5,
        "Crunchyroll": 6,
        "ExcludedIncluded": 7,
    }
    for ident in active_by_key:
        active_by_key[ident].sort(key=lambda a: (priority.get(a.provenance, 9), a.relative_path.casefold()))

    return active_by_key, excluded_keys, preferred_folder_map


ORGANIZED = {"Global", "Manual", "Re_Color", "Re_Fit", "Re_Image"}


def external_references(root: Optional[Path]) -> dict[tuple[int, str], list[Path]]:
    index = defaultdict(list)
    if root and root.is_dir():
        for path in sorted(root.rglob("*")):
            parsed = parse_serif_filename(path.name)
            if parsed and path.is_file():
                index[(parsed[0], format_variant_key(parsed[1]))].append(path)
    return index
