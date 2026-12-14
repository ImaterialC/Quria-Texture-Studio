"""Empirical Serif banner renderer calibrated from Crunchyroll & Manual EN serif assets.

Calibrated Properties (empirically measured across 502 Crunchyroll + 23 Manual + 1,277 JP PNGs):
  - Canvas Dimensions: Exact 1:1 JP canvas dimensions (512x64, 1024x64, 512x32, 1024x32, 256x64).
  - Font: Bold Serif (`Georgia Bold` / `DejaVuSerif-Bold` / `LiberationSerif-Bold`, overridable).
  - Fill: Per-line vertical coral-pink gradient (`#FF6473` -> `#FF8B9B`), 0 stroke, 0 shadow, 0 glow.
  - Line Layout: One line at all canvas heights.
  - Safety: 2x supersampled RGBA with guaranteed zero canvas-boundary clipping.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from quria.core.typography import (
    PIL_AVAILABLE,
    _make_vertical_gradient_rgb,
    resolve_draft_font,
)

if PIL_AVAILABLE:
    from PIL import Image, ImageDraw, ImageFont


# Empirically sampled 5-stop Crunchyroll EN Serif per-line coral-pink vertical gradient
SERIF_PINK_FILL_STOPS: list[tuple[float, tuple[int, int, int]]] = [
    (0.00, (255, 100, 115)),  # #FF6473
    (0.25, (255, 108, 123)),  # #FF6C7B
    (0.50, (255, 118, 134)),  # #FF7686
    (0.75, (255, 130, 145)),  # #FF8291
    (1.00, (255, 139, 155)),  # #FF8B9B
]


def resolve_serif_font(font_path: Optional[Path] = None) -> Optional[Path]:
    """Resolve a Bold Serif font matching Crunchyroll EN serifs, falling back to Bold sans-serif."""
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
    """Verified text exceeds the safe layout floor and needs layout review."""


def wrap_serif_lines(text: str, max_lines: int = 1) -> list[str]:
    """Normalize actual and escaped line breaks. Serif never wraps."""
    return [" ".join((text or "").replace("\\r", " ").replace("\\n", " ").split())]


def render_serif_png(
    text: str, width: int, height: int, font_path: Path, dst_path: Path,
) -> dict[str, Any]:
    """Render at the calibrated vertical size, then squash width only when needed."""
    lines = wrap_serif_lines(text)
    line = lines[0]
    if not line:
        raise ValueError("Cannot render empty Serif text.")
    floor = 16 if height <= 32 else 20
    max_w, max_h = width - 4, height - 4
    width_error = (
        f"Exceeds 25% minimum width floor on {width}x{height}; "
        "flagged for layout review."
    )
    for size in range(max(floor, round(max_h * 0.94)), floor - 1, -1):
        font = ImageFont.truetype(str(font_path), size * 2)
        l, t, r, b = font.getbbox(line)
        mask = Image.new("L", (r - l + 16, b - t + 16))
        ImageDraw.Draw(mask).text((8 - l, 8 - t), line, font=font, fill=255)
        mask = mask.resize(((mask.width + 1) // 2, (mask.height + 1) // 2), Image.Resampling.LANCZOS)
        bounds = mask.getbbox()
        if bounds is None:
            continue
        ink = mask.crop(bounds)
        if ink.height > max_h:
            continue
        if ink.width > 4 * max_w:
            raise SerifFitError(width_error)
        scale = min(1.0, max_w / ink.width)
        if scale < 0.25:
            raise SerifFitError(width_error)
        if scale < 1:
            ink = ink.resize((max_w, ink.height), Image.Resampling.LANCZOS)
        y = (height - ink.height) // 2
        alpha = Image.new("L", (width, height))
        alpha.paste(ink, ((width - ink.width) // 2, y))
        canvas = _make_vertical_gradient_rgb(width, height, y, y + ink.height, SERIF_PINK_FILL_STOPS)
        canvas.putalpha(alpha)
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(dst_path, format="PNG")
        return {"lines": lines, "font_size": size, "scale_x": scale, "horiz_scale": scale,
                "scale_warning": scale < 0.70, "size": (width, height)}
    raise SerifFitError(
        f"Exceeds calibrated vertical fit area on {width}x{height}; flagged for layout review."
    )
