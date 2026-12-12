"""Name texture localization module for Quria Texture Studio."""

from quria.modules.name.assets import AssetInfo, parse_texture_id, scan_en_name_tree
from quria.modules.name.identity import (
    COLLAB_SUFFIX_MARKERS,
    GARUPAN_TAG_RE,
    format_draft_display_name,
    make_identity_resolver,
    sanitize_folder_name,
)
from quria.modules.name.module import NameTextureModule

__all__ = [
    "AssetInfo",
    "COLLAB_SUFFIX_MARKERS",
    "GARUPAN_TAG_RE",
    "NameTextureModule",
    "format_draft_display_name",
    "make_identity_resolver",
    "parse_texture_id",
    "sanitize_folder_name",
    "scan_en_name_tree",
]
