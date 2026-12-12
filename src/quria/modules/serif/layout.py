"""Empirical Serif banner renderer calibrated from Crunchyroll & Manual EN serif assets.

Calibrated Properties (empirically measured across 502 Crunchyroll + 23 Manual + 1,277 JP PNGs):
  - Canvas Dimensions: Exact 1:1 JP canvas dimensions (512x64, 1024x64, 512x32, 1024x32, 256x64).
  - Font: Bold Serif (`Georgia Bold` / `DejaVuSerif-Bold` / `LiberationSerif-Bold`, overridable).
  - Fill: Per-line vertical coral-pink gradient (`#FF6473` -> `#FF8B9B`), 0 stroke, 0 shadow, 0 glow.
  - Line Layout: Strictly 1 line for `height <= 32`; 1 or 2 balanced centered lines for `height >= 64`.
  - Safety: 2x supersampled RGBA with guaranteed zero canvas-boundary clipping.
"""

from __future__ import annotations

import re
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


def _split_balanced_two_lines(text: str) -> list[str]:
    """Split a single string into 2 visually balanced lines, preferring punctuation near midpoint."""
    words = text.split()
    if len(words) <= 1:
        return [text]

    total_len = len(text)
    target = total_len / 2.0
    best_idx = 1
    best_score = float("inf")

    for idx in range(1, len(words)):
        left = " ".join(words[:idx])
        right = " ".join(words[idx:])
        imbalance = abs(len(left) - len(right))
        center_dist = abs(len(left) - target)
        # Prefer natural punctuation pauses (!, ?, ..., ,, —) near the middle
        punct_bonus = 0.0
        if left.endswith(("!", "?", "...", "…", "—", "♪", "☆", "★")):
            punct_bonus = -8.0
        elif left.endswith((",", ";", ":")):
            punct_bonus = -4.0
        score = imbalance + center_dist * 0.5 + punct_bonus
        if score < best_score:
            best_score = score
            best_idx = idx

    return [" ".join(words[:best_idx]), " ".join(words[best_idx:])]


def wrap_serif_lines(text: str, max_lines: int) -> list[str]:
    """Normalize and wrap serif text into 1..max_lines clean lines."""
    raw = (text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\\n", "\n").strip()
    if not raw:
        return [""]

    explicit = [re.sub(r"\s+", " ", ln).strip() for ln in raw.split("\n") if ln.strip()]
    if not explicit:
        return [""]

    if max_lines <= 1:
        return [" ".join(explicit)]

    if len(explicit) == 2:
        return explicit
    if len(explicit) > 2:
        return _split_balanced_two_lines(" ".join(explicit))
    return explicit


def _measure_lines(
    draw: Any,
    lines: list[str],
    font_path: Path,
    font_size: int,
) -> tuple[Any, list[tuple[int, int, int, int]], int, int]:
    font = ImageFont.truetype(str(font_path), font_size)
    bboxes: list[tuple[int, int, int, int]] = []
    max_w = 0
    max_h = 0
    for line in lines:
        bb = draw.textbbox((0, 0), line, font=font, stroke_width=0)
        bboxes.append(bb)
        max_w = max(max_w, bb[2] - bb[0])
        max_h = max(max_h, bb[3] - bb[1])
    return font, bboxes, max_w, max_h


def _choose_lines_and_metrics(
    draw: Any,
    text: str,
    hi_w: int,
    hi_h: int,
    font_path: Path,
    margin_x: int,
    margin_y: int,
) -> tuple[list[str], Any, list[tuple[int, int, int, int]], float, int]:
    """Choose optimal 1-line or 2-line layout, font size, horizontal squeeze, and line gap."""
    allow_two = hi_h >= 120  # 1x height >= 60px (e.g. 64px)
    explicit_lines = wrap_serif_lines(text, max_lines=2 if allow_two else 1)

    avail_w = max(20, hi_w - margin_x * 2)
    avail_h = max(16, hi_h - margin_y * 2)
    min_squeeze = 0.78

    def _fit_candidate(lines: list[str]) -> tuple[Any, list[tuple[int, int, int, int]], float, int, int]:
        n = len(lines)
        gap = max(6, int(round(hi_h * 0.06))) if n > 1 else 0
        # Target crisp readable font size relative to available height per line
        target_h = int((avail_h - gap * (n - 1)) / max(1, n))
        size = max(14, int(round(target_h * 0.94)))
        size = max(14, size - (size % 2))
        min_size = 14 if n > 1 else 16

        while size > min_size:
            font, bboxes, max_w, max_h = _measure_lines(draw, lines, font_path, size)
            total_h = sum(bb[3] - bb[1] for bb in bboxes) + gap * (n - 1)
            if total_h <= avail_h and (max_w * min_squeeze) <= avail_w:
                squeeze = min(1.0, avail_w / max(1.0, float(max_w)))
                return font, bboxes, squeeze, gap, size
            size -= 2

        font, bboxes, max_w, _ = _measure_lines(draw, lines, font_path, min_size)
        squeeze = min(1.0, avail_w / max(1.0, float(max_w)))
        return font, bboxes, squeeze, gap, min_size

    if not allow_two or len(explicit_lines) == 2:
        font, bboxes, squeeze, gap, _ = _fit_candidate(explicit_lines)
        return explicit_lines, font, bboxes, squeeze, gap

    # Height >= 64 with single-line input: compare 1-line vs balanced 2-line
    single_lines = explicit_lines
    f1, bb1, sq1, g1, sz1 = _fit_candidate(single_lines)
    two_lines = _split_balanced_two_lines(single_lines[0])
    if len(two_lines) == 2:
        f2, bb2, sq2, g2, sz2 = _fit_candidate(two_lines)
        # Prefer 2 balanced lines when 1 line would shrink noticeably or squeeze horizontally
        if (sz1 < int(avail_h * 0.56) or sq1 < 0.90) and sz2 >= max(24, int(sz1 * 0.65)):
            return two_lines, f2, bb2, sq2, g2

    return single_lines, f1, bb1, sq1, g1


def _render_serif_attempt(
    text: str,
    width: int,
    height: int,
    font_path: Path,
    margin_x_1x: int,
    margin_y_1x: int,
) -> tuple[Any, list[str], float]:
    scale = 2
    hi_w = width * scale
    hi_h = height * scale
    margin_x = margin_x_1x * scale
    margin_y = margin_y_1x * scale

    probe = Image.new("L", (hi_w, hi_h), 0)
    measure = ImageDraw.Draw(probe)

    lines, font, bboxes, horiz_scale, line_gap = _choose_lines_and_metrics(
        measure, text, hi_w, hi_h, font_path, margin_x, margin_y
    )

    line_heights = [bb[3] - bb[1] for bb in bboxes]
    total_h = sum(line_heights) + line_gap * max(0, len(lines) - 1)
    cur_y = (hi_h - total_h) / 2.0

    final_canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))

    for line, bb, lh in zip(lines, bboxes, line_heights):
        lw = max(1, bb[2] - bb[0])
        buf_w = max(hi_w, lw + 32)
        mask_hi = Image.new("L", (buf_w, hi_h), 0)
        mdraw = ImageDraw.Draw(mask_hi)
        draw_x = (buf_w - lw) / 2.0 - bb[0]
        draw_y = cur_y - bb[1]
        mdraw.text((draw_x, draw_y), line, font=font, fill=255, stroke_width=0)

        if mask_hi.getbbox() is not None:
            if horiz_scale < 0.999:
                scaled_w = max(1, int(round(buf_w * horiz_scale)))
                mask_hi = mask_hi.resize((scaled_w, hi_h), Image.Resampling.LANCZOS)

            line_mask_hi = Image.new("L", (hi_w, hi_h), 0)
            if mask_hi.width <= hi_w:
                line_mask_hi.paste(mask_hi, ((hi_w - mask_hi.width) // 2, 0))
            else:
                crop_x = (mask_hi.width - hi_w) // 2
                line_mask_hi.paste(mask_hi.crop((crop_x, 0, crop_x + hi_w, hi_h)), (0, 0))

            # Downsample 2x supersampled alpha mask cleanly, then apply exact per-line gradient (zero RGB ringing)
            line_mask_1x = line_mask_hi.resize((width, height), Image.Resampling.LANCZOS)
            mbbox = line_mask_1x.getbbox()
            if mbbox is not None:
                grad_rgb = _make_vertical_gradient_rgb(
                    width,
                    height,
                    float(mbbox[1]),
                    float(mbbox[3]),
                    SERIF_PINK_FILL_STOPS,
                )
                line_layer = grad_rgb.convert("RGBA")
                line_layer.putalpha(line_mask_1x)
                final_canvas.alpha_composite(line_layer)

        cur_y += lh + line_gap

    return final_canvas, lines, horiz_scale


def render_serif_png(
    text: str,
    width: int,
    height: int,
    font_path: Path,
    dst_path: Path,
) -> dict[str, Any]:
    """Render a 2x-supersampled Crunchyroll-calibrated EN Serif banner PNG with zero clipping."""
    if not PIL_AVAILABLE:
        raise RuntimeError("Pillow is required for Serif draft rendering. Install with: pip install Pillow")
    if not font_path.is_file():
        raise FileNotFoundError(f"Font file not found: {font_path}")
    cleaned = (text or "").strip()
    if not cleaned:
        raise ValueError("Cannot render empty Serif text.")

    # Guarantee zero canvas-boundary clipping across all dimensions (including 256x64 and 512x32)
    margin_x = max(4, int(round(width * 0.015)))
    margin_y = 3 if height >= 48 else 2
    final_img = None
    used_lines: list[str] = []
    used_squeeze = 1.0

    for attempt in range(4):
        img, used_lines, used_squeeze = _render_serif_attempt(
            cleaned,
            width,
            height,
            font_path,
            margin_x_1x=margin_x + attempt * 4,
            margin_y_1x=margin_y + attempt * 2,
        )
        bounds = img.getchannel("A").getbbox()
        if bounds is not None and bounds[0] > 0 and bounds[1] > 0 and bounds[2] < width and bounds[3] < height:
            final_img = img
            break
        final_img = img

    assert final_img is not None
    # Hard safety clamp if ultra-extreme string still kissed a 1px edge during Lanczos downsampling
    bounds = final_img.getchannel("A").getbbox()
    if bounds is not None and (bounds[0] <= 0 or bounds[1] <= 0 or bounds[2] >= width or bounds[3] >= height):
        inset_w = max(4, width - 4)
        inset_h = max(4, height - 4)
        shrunk = final_img.resize((inset_w, inset_h), Image.Resampling.LANCZOS)
        padded = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        padded.alpha_composite(shrunk, dest=((width - inset_w) // 2, (height - inset_h) // 2))
        final_img = padded

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    final_img.save(dst_path, format="PNG")
    return {
        "lines": used_lines,
        "horiz_scale": used_squeeze,
        "size": (width, height),
    }
