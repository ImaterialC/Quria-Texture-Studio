"""Active EN Name texture tree scanner and template selection helpers."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from quria.core.database import STYLE_GOLDEN, STYLE_PINK, STYLE_UNKNOWN, UnitRecord
from quria.core.guards import ProtectedPathError, sha256_file
from quria.core.name_resolver import voices_conflict
from quria.core.name_paths import discover_name_textures
from quria.core.recolor import classify_png_palette, read_png_dimensions
from quria.modules.name.identity import sanitize_folder_name


CHARA_NAME_RE = re.compile(r"^chara_name_(\d+)\.png$", re.IGNORECASE)


@dataclass(frozen=True)
class AssetInfo:
    """Metadata for a single PNG file on disk in the active EN tree."""

    texture_id: int
    path: Path
    relative_path: str
    width: int
    height: int
    sha256: str
    palette: str
    pink_pixels: int
    gold_pixels: int
    provenance: str  # Global, Manual, Re_Color, Re_Image, Root, ExcludedIncluded
    folder_hint: str
    in_excluded_dir: bool


def parse_texture_id(filename: str) -> Optional[int]:
    """Extract numeric texture ID from chara_name_<id>.png."""
    match = CHARA_NAME_RE.match(filename)
    return int(match.group(1)) if match else None


def scan_en_name_tree(
    en_root: Path,
    *,
    global_subdir: str = "Global",
    manual_subdir: str = "Manual",
    recolor_subdir: str = "Re_Color",
    reimage_subdir: str = "Re_Image",
    excluded_release_dirs: Iterable[str] = ("New folder", "[Dump]", "Template"),
    include_excluded: bool = False,
) -> tuple[dict[int, list[AssetInfo]], set[int], dict[str, str], set[int]]:
    """Index existing active EN Name assets across Global/, Manual/, Re_Color/, Re_Image/."""
    active_by_id: dict[int, list[AssetInfo]] = defaultdict(list)
    excluded_ids: set[int] = set()
    preferred_folder_map: dict[str, str] = {}
    collab_texture_ids: set[int] = set()

    if not en_root.exists():
        return active_by_id, excluded_ids, preferred_folder_map, collab_texture_ids

    excluded_lower = {d.casefold() for d in excluded_release_dirs}
    global_lower = global_subdir.casefold()
    manual_lower = manual_subdir.casefold()
    recolor_lower = recolor_subdir.casefold()
    reimage_lower = reimage_subdir.casefold()

    # Harvest canonical character folder capitalization from Global/ (or legacy Crunchyroll/)
    for ref_sub in (global_subdir, "Crunchyroll"):
        ref_dir = en_root / ref_sub
        if ref_dir.is_dir():
            for child in sorted(ref_dir.iterdir()):
                if child.is_dir() and child.name.casefold() != "[colab]":
                    key = child.name.casefold()
                    if key not in preferred_folder_map:
                        preferred_folder_map[key] = sanitize_folder_name(child.name)

    for png_path in sorted(en_root.rglob("*.png")):
        texture_id = parse_texture_id(png_path.name)
        if texture_id is None:
            continue
        rel = png_path.relative_to(en_root)
        parts_lower = [p.casefold() for p in rel.parts[:-1]]

        in_excluded = any(part in excluded_lower for part in parts_lower)
        if "[colab]" in parts_lower:
            collab_texture_ids.add(texture_id)

        if in_excluded and not include_excluded:
            excluded_ids.add(texture_id)
            continue

        top_dir = rel.parts[0] if len(rel.parts) > 1 else "root"
        top_lower = top_dir.casefold()
        if top_lower in {global_lower, "crunchyroll"}:
            provenance = "Global"
        elif top_lower in {manual_lower, "custom"}:
            provenance = "Manual"
        elif top_lower == recolor_lower:
            provenance = "Re_Color"
        elif top_lower == reimage_lower:
            provenance = "Re_Image"
        elif in_excluded:
            provenance = "ExcludedIncluded"
        else:
            provenance = "Root"

        folder_hint = rel.parts[1] if len(rel.parts) > 2 else top_dir
        width, height = read_png_dimensions(png_path)
        palette, pink_px, gold_px = classify_png_palette(png_path)
        info = AssetInfo(
            texture_id=texture_id,
            path=png_path,
            relative_path=rel.as_posix(),
            width=width,
            height=height,
            sha256=sha256_file(png_path),
            palette=palette,
            pink_pixels=pink_px,
            gold_pixels=gold_px,
            provenance=provenance,
            folder_hint=folder_hint,
            in_excluded_dir=in_excluded,
        )
        active_by_id[texture_id].append(info)

    return active_by_id, excluded_ids, preferred_folder_map, collab_texture_ids


def global_reference_path(config) -> Optional[Path]:
    """The user selects the shared EN datamine unit root, or a standalone Name root."""
    return config.global_name_reference_path


def assert_reference_isolated(config) -> None:
    """Protect external originals and the active Name tree against staging writes."""
    external = config.resolve_path(config.sources.global_datamine_root)
    active = config.active_en_path_for("name")
    work = config.work_path_for("name").resolve()
    def overlaps(left, right):
        return left is not None and right is not None and (
            left == right or left in right.parents or right in left.parents
        )
    if overlaps(active, work):
        raise ProtectedPathError("Name staging must be separate from the active EN Name tree.")
    if overlaps(external, work) or overlaps(external, active):
        raise ProtectedPathError("Global original source must be separate from EN destination and staging.")


def select_global_references(config, active_by_id: dict[int, list[AssetInfo]]) -> tuple[dict[int, list[AssetInfo]], str]:
    """Use external originals exclusively when any matching Name files exist.

    Only when the external source is absent/empty, use repository Global (legacy
    Crunchyroll included). Never fill holes from modified/generated assets.
    """
    path = global_reference_path(config)
    if path is not None and path.is_dir():
        files = discover_name_textures(path)
        if files:
            refs = {}
            for tid, png in files.items():
                w, h = read_png_dimensions(png)
                palette, pink, gold = classify_png_palette(png)
                refs[tid] = [AssetInfo(tid, png, png.relative_to(path).as_posix(),
                                       w, h, sha256_file(png), palette, pink, gold,
                                       "Global", "", False)]
            return refs, "EXTERNAL_GLOBAL"
    for folder in (config.outputs.global_subdir, "Crunchyroll"):
        refs = {}
        for tid, assets in active_by_id.items():
            official = [asset for asset in assets if asset.provenance == "Global"
                        and asset.relative_path.split("/", 1)[0].casefold() == folder.casefold()]
            if official:
                refs[tid] = official
        if refs:
            return refs, "REPO_GLOBAL_FALLBACK"
    return {}, "REPO_GLOBAL_FALLBACK"


def build_template_index(
    active_by_id: dict[int, list[AssetInfo]],
    db_records: dict[int, UnitRecord],
    *, observed_palette: bool = False,
) -> dict[str, dict[str, list[AssetInfo]]]:
    """Index existing EN assets by (character_key -> style -> [AssetInfo])."""
    index: dict[str, dict[str, list[AssetInfo]]] = defaultdict(lambda: defaultdict(list))
    for tex_id, assets in active_by_id.items():
        record = db_records.get(tex_id)
        if record is None or record.mapping_status != "MAPPED":
            continue
        for asset in assets:
            style = asset.palette if observed_palette else record.target_style
            if not observed_palette and style not in (STYLE_PINK, STYLE_GOLDEN):
                style = asset.palette if asset.palette in (STYLE_PINK, STYLE_GOLDEN) else STYLE_UNKNOWN
            if style in (STYLE_PINK, STYLE_GOLDEN):
                index[record.character_key][style].append(asset)
    return index


def filter_voice_compatible_templates(
    candidates: list[AssetInfo],
    target_voice_jp: str,
    db_records: dict[int, UnitRecord],
) -> list[AssetInfo]:
    """Structural VA-parity guardrail: reject EN templates whose non-empty voice_jp differs."""
    compatible: list[AssetInfo] = []
    for asset in candidates:
        src_rec = db_records.get(asset.texture_id)
        src_voice = src_rec.voice_jp if src_rec is not None else ""
        if voices_conflict(src_voice, target_voice_jp):
            continue
        compatible.append(asset)
    return compatible


def pick_best_template(
    candidates: list[AssetInfo],
    expected_size: tuple[int, int],
    *, preferred_id: Optional[int] = None,
) -> tuple[Optional[AssetInfo], Optional[AssetInfo]]:
    """Select the highest-priority EN template matching dimensions, plus any mismatched fallback.

    Priority order: Global > Manual > Re_Color > Re_Image > Root > ExcludedIncluded.
    """
    priority = {
        "Global": 0,
        "Manual": 1,
        "Re_Color": 2,
        "Re_Image": 3,
        "Root": 4,
        "ExcludedIncluded": 5,
    }
    ordered = sorted(candidates, key=lambda a: (priority.get(a.provenance, 9), a.texture_id != preferred_id, a.texture_id))
    for asset in ordered:
        if (asset.width, asset.height) == expected_size:
            return asset, None
    return None, (ordered[0] if ordered else None)
