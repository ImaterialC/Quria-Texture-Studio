"""Character identity resolution, collab/homonym isolation, and Round 6A display formatting."""

from __future__ import annotations

import re

from quria.core.database import UnitRecord, has_duo_marker
from quria.core.name_resolver import NameResolver, PAREN_SUFFIX_RE


GARUPAN_TAG_RE = re.compile(
    r"\s*[\(\uFF08]\s*(?:garupan|gup|girls\s*(?:und|&)\s*panzer|ガルパン)\s*[\)\uFF09]\s*$",
    re.IGNORECASE,
)
INVALID_FS_CHARS_RE = re.compile(r'[<>:"/\\|?*]+')

COLLAB_SUFFIX_MARKERS = (
    "im@s",
    "imas",
    "deremas",
    "re:zero",
    "shadowverse",
    "granblue",
    "gbf",
    "zombie land saga",
    "zls",
    "love live",
    "konosuba",
    "danmachi",
    "garupan",
    "gup",
    "girls und panzer",
    "girls & panzer",
    "ガルパン",
    "uma",
    "umamusume",
    "ウマ娘",
    "collab",
    "colab",
)

# Short ASCII markers that must match whole words to avoid false positives (e.g. "human").
WORD_BOUNDARY_COLLAB_MARKERS = frozenset({"gup", "uma"})


def sanitize_folder_name(name: str) -> str:
    """Produce a safe, normalized cross-platform folder name."""
    cleaned = INVALID_FS_CHARS_RE.sub("_", name).strip().strip(".")
    if not cleaned:
        return "Unknown"
    if cleaned.islower() and cleaned.isalpha():
        return cleaned.capitalize()
    return cleaned


def matches_collab_suffix(suffix_lower: str) -> bool:
    """Check whether a parenthetical suffix denotes a collaboration franchise."""
    if not suffix_lower:
        return False
    for marker in COLLAB_SUFFIX_MARKERS:
        if marker in WORD_BOUNDARY_COLLAB_MARKERS:
            if re.search(rf"(?<![a-z0-9]){re.escape(marker)}(?![a-z0-9])", suffix_lower):
                return True
        elif marker in suffix_lower:
            return True
    return False


def format_draft_display_name(record: UnitRecord) -> str:
    """Format Line 1 draft display text preserving homonym-only (GuP) on 1393 Maho.

    For Garupan collab units, preserves the normalized `(GuP)` suffix ONLY on
    homonym collisions (e.g., `1393 Maho (Garupan)` -> `Maho (GuP)`), and strips
    `(Garupan)` / `(GuP)` / `(Girls und Panzer)` from non-colliding collab units
    (`1392 Miho` -> `Miho`, `1394 Erika` -> `Erika`). Non-Garupan collab tags
    (e.g. `Rin (IM@S CG)`) remain unchanged.
    """
    text = (record.base_character or record.unit_name).strip()
    if not text:
        return "Unknown"
    if record.is_collab and GARUPAN_TAG_RE.search(text):
        if record.is_homonym:
            return GARUPAN_TAG_RE.sub(" (GuP)", text).strip()
        return GARUPAN_TAG_RE.sub("", text).strip()
    return text


def make_identity_resolver(name_resolver: NameResolver):
    """Build an identity_fn closure bound to the active NameResolver."""

    def resolve_character_identity(
        unit_name: str,
        texture_id: int,
        known_collab_names: set[str],
        preferred_folder_map: dict[str, str],
        force_collab_homonym: bool = False,
        unit_name_jp: str = "",
    ) -> tuple[str, str, str, bool, bool]:
        """Return (base_character, character_key, folder_name, is_collab, is_duo)."""
        raw = name_resolver.canonicalize_en(unit_name.strip())
        if not raw:
            return "", f"unknown::{texture_id}", "Unknown", False, False

        is_duo = has_duo_marker(raw) or has_duo_marker(unit_name_jp)
        if is_duo:
            norm = raw.casefold()
            return raw, f"duo::{norm}", "[Duo]", False, True

        match = PAREN_SUFFIX_RE.search(raw)
        suffix = match.group(1).strip() if match else ""
        suffix_lower = suffix.casefold()

        if force_collab_homonym or matches_collab_suffix(suffix_lower):
            base = raw
            return base, f"collab::{base.casefold()}", "[Colab]", True, False

        base = PAREN_SUFFIX_RE.sub("", raw).strip() if match else raw
        base_lower = base.casefold()

        if base_lower in known_collab_names or raw.casefold() in known_collab_names:
            return base, f"collab::{base_lower}", "[Colab]", True, False

        folder = preferred_folder_map.get(base_lower, sanitize_folder_name(base))
        return base, f"chara::{base_lower}", folder, False, False

    return resolve_character_identity
