"""Empirical Serif banner renderer with a deterministic three-stage fit waterfall."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional, Sequence

from quria.core.typography import (
    PIL_AVAILABLE,
    FontSpec,
    _make_vertical_gradient_rgb,
    render_text_mask_with_fallback,
    resolve_draft_font,
)
from quria.modules.serif.dimensions import fit_ink_to_canvas

if PIL_AVAILABLE:
    from PIL import Image


SERIF_PINK_FILL_STOPS: list[tuple[float, tuple[int, int, int]]] = [
    (0.00, (255, 100, 115)),
    (0.25, (255, 108, 123)),
    (0.50, (255, 118, 134)),
    (0.75, (255, 130, 145)),
    (1.00, (255, 139, 155)),
]


def resolve_serif_font(font_path: Optional[Path] = None) -> Optional[Path]:
    if font_path is not None:
        if font_path.is_file():
            return font_path
        raise FileNotFoundError(f"Font file not found: {font_path}")
    candidates = [
        Path("C:/Windows/Fonts/georgiab.ttf"),
        Path("C:/Windows/Fonts/GEORGIAB.TTF"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"),
        Path("/usr/share/fonts/truetype/liberation2/LiberationSerif-Bold.ttf"),
        Path("C:/Windows/Fonts/timesbd.ttf"),
        Path("C:/Windows/Fonts/TIMESBD.TTF"),
        Path("C:/Windows/Fonts/cambriab.ttf"),
        Path("/System/Library/Fonts/Supplemental/Georgia Bold.ttf"),
        Path("/Library/Fonts/Georgia Bold.ttf"),
        Path("/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    linux_fonts = Path("/usr/share/fonts")
    if linux_fonts.is_dir():
        for name in ("DejaVuSerif-Bold.ttf", "LiberationSerif-Bold.ttf"):
            for found in linux_fonts.rglob(name):
                if found.is_file():
                    return found
    return resolve_draft_font(None)


class SerifFitError(ValueError):
    """Raised only when a text draft cannot produce visible glyphs."""


def wrap_serif_lines(text: str, max_lines: int = 1) -> list[str]:
    return [" ".join((text or "").replace("\\r", " ").replace("\\n", " ").split())]


def render_serif_png(
    text: str,
    width: int,
    height: int,
    font_path: Path,
    dst_path: Path,
    *,
    fallback_fonts: Optional[Sequence[FontSpec]] = None,
) -> dict[str, Any]:
    """Render a visible proposal even beyond the automatic 10%/50% fit limits."""
    lines = wrap_serif_lines(text)
    line = lines[0]
    if not line:
        raise ValueError("Cannot render empty Serif text.")
    floor = 16 if height <= 32 else 20
    size = max(floor, round(height * 0.94))
    mask, fallback_used, fallback_glyphs, missing_glyphs = render_text_mask_with_fallback(
        line,
        font_path,
        size * 2,
        fallback_fonts=fallback_fonts,
    )
    mask = mask.resize(((mask.width + 1) // 2, (mask.height + 1) // 2), Image.Resampling.LANCZOS)
    bounds = mask.getbbox()
    if bounds is None:
        raise SerifFitError("Serif text produced no visible glyphs.")
    ink = mask.crop(bounds)
    fitted, metrics = fit_ink_to_canvas(ink, (width, height))
    final_bounds = fitted.getbbox()
    y0 = final_bounds[1] if final_bounds else 0
    y1 = final_bounds[3] if final_bounds else height
    canvas = _make_vertical_gradient_rgb(width, height, y0, y1, SERIF_PINK_FILL_STOPS)
    canvas.putalpha(fitted)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dst_path, format="PNG")
    height_ratio = metrics["height_ratio"]
    resize_scale = height_ratio
    limit_exceeded = metrics["limit_exceeded"]
    return {
        "lines": lines,
        "font_size": size,
        "scale_x": metrics["scale_x"],
        "horiz_scale": metrics["scale_x"],
        "resize_scale": resize_scale,
        "height_ratio": height_ratio,
        "limit_exceeded": limit_exceeded,
        "action": "OVER_LIMIT_PROPOSAL" if limit_exceeded else "DRAFT_RENDERED",
        "problem": "OVER_LIMIT_PROPOSAL" if limit_exceeded else "",
        "scale_warning": metrics["scale_x"] < 0.70 or height_ratio < 1.00,
        "size": (width, height),
        "fallback_fonts": fallback_used,
        "fallback_glyphs": fallback_glyphs,
        "missing_glyphs": missing_glyphs,
    }
