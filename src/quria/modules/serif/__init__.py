"""Serif (`chara_serif_<unit_id>[_<nn>].png`) texture localization module."""

from quria.modules.serif.assets import CHARA_SERIF_RE, format_variant_key, parse_serif_filename, variant_display_label
from quria.modules.serif.layout import SERIF_PINK_FILL_STOPS, render_serif_png, resolve_serif_font
from quria.modules.serif.module import SerifTextureModule
from quria.modules.serif.text_resolver import SerifTextResolver, add_serif_override

__all__ = [
    "CHARA_SERIF_RE",
    "SERIF_PINK_FILL_STOPS",
    "SerifTextResolver",
    "SerifTextureModule",
    "add_serif_override",
    "format_variant_key",
    "parse_serif_filename",
    "render_serif_png",
    "resolve_serif_font",
    "variant_display_label",
]
