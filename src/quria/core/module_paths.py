"""Deterministic module routing from shared datamine and translation roots."""

from __future__ import annotations

from pathlib import Path

ALPHA_PARTS = ("src", "BepInEx", "Translation", "en", "Other", "Alpha")
MODULE_FOLDERS = {"name": "Name", "serif": "Serif", "caravan": "Caravan"}
CARAVAN_JP = ("a", "caravan", "texture", "buddy")


def module_folder(module_id: str) -> str:
    try:
        return MODULE_FOLDERS[module_id.strip().lower()]
    except KeyError as err:
        raise ValueError(f"Unsupported texture module: {module_id}") from err


def translation_repo_root(path: Path) -> Path:
    """Upgrade a canonical Alpha/module/provenance path to its repository root."""
    suffix = tuple(p.casefold() for p in ALPHA_PARTS)
    for candidate in (path, *path.parents):
        if tuple(p.casefold() for p in candidate.parts[-len(suffix):]) == suffix:
            return candidate.parents[len(suffix) - 1]
    return path


def datamine_root(path: Path) -> Path:
    """Upgrade known a/unit/name or a/unit/serif leaf paths without guessing."""
    for candidate in (path, *path.parents):
        if tuple(p.casefold() for p in candidate.parts[-4:]) == CARAVAN_JP:
            return candidate.parents[3]
        if (candidate.name.casefold() in {"name", "serif"}
                and candidate.parent.name.casefold() == "unit"
                and candidate.parent.parent.name.casefold() == "a"):
            return candidate.parent.parent.parent
    if path.name.casefold() == "unit" and path.parent.name.casefold() == "a":
        return path.parent.parent
    return path


def resolve_en_module(path: Path, module_id: str) -> Path:
    folder = module_folder(module_id)
    root = translation_repo_root(path)
    alpha = root.joinpath(*ALPHA_PARTS)
    if module_id.casefold() == "caravan":
        return alpha / folder
    if (root != path or alpha.is_dir() or (root / ".git").exists()
            or root.name.casefold() == "priconnere-tl"
            or (root / "src" / "BepInEx").is_dir()):
        return alpha / folder
    if root.name.casefold() == "alpha":
        return root / folder
    # Legacy standalone module folders remain valid for their own module.
    if root.name.casefold() in MODULE_FOLDERS:
        return root.parent / folder if root.name.casefold() != module_id.casefold() else root
    if module_id.casefold() == "name":
        return root
    # Never silently use an arbitrary legacy Name tree for Serif.
    return root / folder


def resolve_jp_module(path: Path, module_id: str) -> Path:
    folder = module_folder(module_id).lower()
    root = datamine_root(path)
    if folder == "caravan":
        return root.joinpath(*CARAVAN_JP)
    unit = root / "a" / "unit"
    if root != path or unit.is_dir():
        return unit / folder
    if root.name.casefold() in MODULE_FOLDERS and root.name.casefold() != folder:
        return root.parent / folder
    # Flat/mixed ZIP or custom datamine root: module filename filtering is authoritative.
    return root
