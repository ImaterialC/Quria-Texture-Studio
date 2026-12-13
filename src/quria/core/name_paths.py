"""Name texture path diagnostics shared by preflight and processing."""

from __future__ import annotations

import re
from pathlib import Path

NAME_RE = re.compile(r"^chara_name_(\d+)\.png$", re.IGNORECASE)
SERIF_RE = re.compile(r"^chara_serif_\d+(?:_\d+)?\.png$", re.IGNORECASE)


def discover_name_textures(root: Path) -> dict[int, Path]:
    """Index nested JP Name PNGs without silently choosing duplicate IDs."""
    result: dict[int, Path] = {}
    for path in sorted(root.rglob("*")):
        match = NAME_RE.fullmatch(path.name)
        if not match or not path.is_file():
            continue
        tid = int(match.group(1))
        if tid in result:
            raise ValueError(f"Duplicate JP Name texture ID {tid}: {result[tid]} and {path}")
        result[tid] = path
    return result


def require_name_textures(root: Path) -> dict[int, Path]:
    result = discover_name_textures(root)
    if not result:
        raise ValueError(
            f"No chara_name_<id>.png files found in JP source: {root}. "
            "Select the Name datamine folder, not Serif or an empty folder."
        )
    return result


def name_root_issue(root: Path, provenance_folders: tuple[str, ...]) -> str:
    """Detect common wrong output roots; allow a deliberately empty Name root."""
    parts = {part.casefold() for part in root.parts[-2:]}
    if "serif" in parts:
        return f"Name mode cannot use the Serif output folder: {root}. Select Alpha/Name."
    if root.name.casefold() in {p.casefold() for p in (*provenance_folders, "Crunchyroll", "Custom")}:
        return f"Select the parent Name folder, not its provenance subfolder: {root.parent}"
    return ""
