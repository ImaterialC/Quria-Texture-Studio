"""Round 6A 2x-supersampled Pillow typography, gradient, and luminous halo renderer."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from quria.core.database import STYLE_PINK
from quria.core.name_resolver import PAREN_SUFFIX_RE

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    PIL_AVAILABLE = True
except ImportError:
    Image = None  # type: ignore[assignment]
    ImageDraw = None  # type: ignore[assignment]
    ImageFilter = None  # type: ignore[assignment]
    ImageFont = None  # type: ignore[assignment]
    PIL_AVAILABLE = False


# Empirically sampled official Crunchyroll GOLDEN & PINK vertical gradient stops
DRAFT_GOLDEN_FILL_STOPS: list[tuple[float, tuple[int, int, int]]] = [
    (0.00, (255, 255, 255)),
    (0.24, (255, 246, 214)),
    (0.52, (253, 224, 140)),
    (0.84, (252, 198, 106)),
    (1.00, (240, 180, 92)),
]
DRAFT_GOLDEN_STROKE_L1_STOPS: list[tuple[float, tuple[int, int, int]]] = [
    (0.00, (204, 138, 34)),
    (0.35, (194, 134, 29)),
    (0.68, (150, 105, 26)),
    (1.00, (108, 76, 24)),
]
DRAFT_GOLDEN_STROKE_L2_STOPS: list[tuple[float, tuple[int, int, int]]] = [
    (0.00, (201, 133, 38)),
    (0.45, (148, 102, 34)),
    (1.00, (108, 75, 24)),
]
DRAFT_PINK_FILL_STOPS: list[tuple[float, tuple[int, int, int]]] = [
    (0.00, (255, 255, 255)),
    (0.26, (255, 243, 250)),
    (0.55, (255, 212, 232)),
    (0.85, (255, 184, 216)),
    (1.00, (249, 152, 196)),
]
DRAFT_PINK_STROKE_L1_STOPS: list[tuple[float, tuple[int, int, int]]] = [
    (0.00, (238, 96, 156)),
    (0.45, (226, 106, 157)),
    (0.75, (212, 100, 150)),
    (1.00, (198, 94, 144)),
]
DRAFT_PINK_STROKE_L2_STOPS: list[tuple[float, tuple[int, int, int]]] = [
    (0.00, (234, 106, 157)),
    (0.50, (204, 85, 136)),
    (1.00, (186, 66, 118)),
]


def resolve_draft_font(font_path: Optional[Path] = None) -> Optional[Path]:
    """Resolve a non-condensed Bold sans-serif font (DejaVuSans-Bold on Linux CI, Arial Bold on Windows/macOS)."""
    if font_path is not None:
        if font_path.is_file():
            return font_path
        raise FileNotFoundError(f"Font file not found: {font_path}")

    candidates = [
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"),
        Path("C:/Windows/Fonts/arialbd.ttf"),
        Path("C:/Windows/Fonts/ARIALBD.TTF"),
        Path("C:/Windows/Fonts/ARLRDBD.TTF"),
        Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        Path("/Library/Fonts/Arial Bold.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSansNarrow-Bold.ttf"),
        Path("C:/Windows/Fonts/ARIALNB.TTF"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate

    linux_fonts = Path("/usr/share/fonts")
    if linux_fonts.is_dir():
        preferred_names = (
            "DejaVuSans-Bold.ttf",
            "LiberationSans-Bold.ttf",
            "DejaVuSansCondensed-Bold.ttf",
            "LiberationSansNarrow-Bold.ttf",
        )
        for name in preferred_names:
            for found in linux_fonts.rglob(name):
                if found.is_file():
                    return found

    return None


def _apply_edge_feather(alpha_img: Any, margin_px: int = 4, ramp_px: int = 10) -> Any:
    """Smoothly taper glow alpha to 0 near canvas edges so wide cloud halos never clip hard."""
    width, height = alpha_img.size

    def _ramp(idx: int, limit: int) -> float:
        dist = min(idx, limit - 1 - idx)
        if dist < margin_px:
            return 0.0
        if dist < margin_px + ramp_px:
            return (dist - margin_px) / float(ramp_px)
        return 1.0

    rx = [_ramp(x, width) for x in range(width)]
    ry = [_ramp(y, height) for y in range(height)]
    src = alpha_img.tobytes()
    out = bytearray(len(src))
    for y in range(height):
        wy = ry[y]
        if wy <= 0.0:
            continue
        row_off = y * width
        if wy >= 0.999:
            for x in range(width):
                wx = rx[x]
                if wx >= 0.999:
                    out[row_off + x] = src[row_off + x]
                elif wx > 0.0:
                    out[row_off + x] = int(src[row_off + x] * wx)
        else:
            for x in range(width):
                wx = rx[x]
                if wx > 0.0:
                    out[row_off + x] = int(src[row_off + x] * wy * wx)
    return Image.frombytes("L", (width, height), bytes(out))


def _interpolate_gradient_color(
    t: float,
    stops: list[tuple[float, tuple[int, int, int]]],
) -> tuple[int, int, int]:
    """Evaluate a multi-stop RGB gradient at normalized position t in [0, 1]."""
    if t <= stops[0][0]:
        return stops[0][1]
    if t >= stops[-1][0]:
        return stops[-1][1]
    for idx in range(len(stops) - 1):
        p0, c0 = stops[idx]
        p1, c1 = stops[idx + 1]
        if p0 <= t <= p1:
            span = max(1e-6, p1 - p0)
            frac = (t - p0) / span
            return (
                int(round(c0[0] + (c1[0] - c0[0]) * frac)),
                int(round(c0[1] + (c1[1] - c0[1]) * frac)),
                int(round(c0[2] + (c1[2] - c0[2]) * frac)),
            )
    return stops[-1][1]


def _make_vertical_gradient_rgb(
    width: int,
    height: int,
    y_top: float,
    y_bottom: float,
    stops: list[tuple[float, tuple[int, int, int]]],
) -> Any:
    """Create a vertical multi-stop gradient RGB image spanning [y_top, y_bottom]."""
    strip = Image.new("RGB", (1, height))
    span = max(1.0, y_bottom - y_top)
    col_pixels = [
        _interpolate_gradient_color(max(0.0, min(1.0, (y - y_top) / span)), stops)
        for y in range(height)
    ]
    strip.putdata(col_pixels)
    return strip.resize((width, height), Image.Resampling.NEAREST)


def _composite_centered_x(canvas: Any, layer: Any) -> None:
    """Alpha-composite layer onto canvas horizontally centered without out-of-bounds errors."""
    cw, ch = canvas.size
    lw, lh = layer.size
    if lw <= cw:
        canvas.alpha_composite(layer, dest=((cw - lw) // 2, 0))
    else:
        crop_x = (lw - cw) // 2
        cropped = layer.crop((crop_x, 0, crop_x + cw, min(ch, lh)))
        canvas.alpha_composite(cropped, dest=(0, 0))


def _render_mask_styled_line(
    buf_size: tuple[int, int],
    mask_outer: Any,
    mask_inner: Any,
    fill_stops: Optional[list[tuple[float, tuple[int, int, int]]]],
    solid_fill_rgb: Optional[tuple[int, int, int]],
    stroke_stops: list[tuple[float, tuple[int, int, int]]],
    shadow_offset: tuple[int, int],
    shadow_blur: float,
    shadow_opacity: float = 0.48,
    white_outer_glow: bool = False,
    horiz_scale: float = 1.0,
) -> Any:
    """Render shadow/glow + gradient stroke + fill for a single text line and apply horiz_scale."""
    width, height = buf_size
    layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))

    bbox = mask_outer.getbbox()
    if bbox is None:
        return layer
    y_top, y_bottom = float(bbox[1]), float(bbox[3])

    if white_outer_glow:
        dilated = mask_outer.filter(ImageFilter.MaxFilter(size=5))
        glow_mask = dilated.filter(ImageFilter.GaussianBlur(radius=6.0))
        glow_mask = glow_mask.point(lambda a: int(round(a * (225.0 / 255.0))))
        glow_layer = Image.new("RGBA", (width, height), (255, 255, 255, 0))
        glow_layer.putalpha(glow_mask)
        layer.alpha_composite(glow_layer)
    elif shadow_opacity > 0.0:
        shadow_mask = Image.new("L", (width, height), 0)
        shadow_mask.paste(mask_outer, shadow_offset)
        if shadow_blur > 0.0:
            shadow_mask = shadow_mask.filter(ImageFilter.GaussianBlur(radius=shadow_blur))
        shadow_mask = shadow_mask.point(lambda a: int(round(a * shadow_opacity)))
        shadow_layer = Image.new("RGBA", (width, height), (36, 36, 40, 0))
        shadow_layer.putalpha(shadow_mask)
        layer.alpha_composite(shadow_layer)

    stroke_rgb = _make_vertical_gradient_rgb(width, height, y_top, y_bottom, stroke_stops)
    stroke_layer = stroke_rgb.convert("RGBA")
    stroke_layer.putalpha(mask_outer)
    layer.alpha_composite(stroke_layer)

    inner_bbox = mask_inner.getbbox()
    if inner_bbox is not None:
        if fill_stops is not None:
            fill_rgb = _make_vertical_gradient_rgb(
                width, height, float(inner_bbox[1]), float(inner_bbox[3]), fill_stops
            )
            fill_layer = fill_rgb.convert("RGBA")
        else:
            rgb = solid_fill_rgb or (255, 255, 255)
            fill_layer = Image.new("RGBA", (width, height), (rgb[0], rgb[1], rgb[2], 0))
        fill_layer.putalpha(mask_inner)
        layer.alpha_composite(fill_layer)

    if horiz_scale < 0.999:
        scaled_w = max(1, int(round(width * horiz_scale)))
        layer = layer.resize((scaled_w, height), Image.Resampling.LANCZOS)

    return layer


def _solve_font_size_for_cap_height(
    draw: Any,
    font_path: Path,
    target_cap_h: float,
    min_size: int = 14,
) -> int:
    """Return an even font point size whose rendered 'H' cap-height matches target_cap_h."""
    probe_font = ImageFont.truetype(str(font_path), 100)
    b_cap = draw.textbbox((0, 0), "H", font=probe_font, stroke_width=0, anchor="ls")
    cap_ratio = max(0.35, (b_cap[3] - b_cap[1]) / 100.0)
    size = max(min_size, int(round(target_cap_h / cap_ratio)))
    return max(min_size, size - (size % 2))


def _measure_line1(
    draw: Any,
    main_part: str,
    tag_part: str,
    font_path: Path,
    size1: int,
) -> dict[str, Any]:
    """Measure Line 1 anchored on baseline ('ls'), with baseline-aligned inline collab tag."""
    font_main = ImageFont.truetype(str(font_path), size1)
    b_cap = draw.textbbox((0, 0), "H", font=font_main, stroke_width=0, anchor="ls")
    cap_h = b_cap[3] - b_cap[1]
    stroke_main = max(5, int(round(cap_h * 0.090)))
    b_main = draw.textbbox((0, 0), main_part, font=font_main, stroke_width=stroke_main, anchor="ls")
    w_main = b_main[2] - b_main[0]
    h_main = b_main[3] - b_main[1]

    if tag_part:
        size_tag = max(14, int(round(size1 * 0.76)))
        font_tag = ImageFont.truetype(str(font_path), size_tag)
        b_tag_cap = draw.textbbox((0, 0), "H", font=font_tag, stroke_width=0, anchor="ls")
        tag_cap_h = b_tag_cap[3] - b_tag_cap[1]
        stroke_tag = max(4, int(round(tag_cap_h * 0.090)))
        b_tag = draw.textbbox((0, 0), tag_part, font=font_tag, stroke_width=stroke_tag, anchor="ls")
        w_tag = b_tag[2] - b_tag[0]
        h_tag = b_tag[3] - b_tag[1]
        inline_gap = max(6, int(round(size1 * 0.085)))
        total_w = w_main + inline_gap + w_tag
        cap_mid = (-cap_h) / 2.0
        tag_mid_dy = cap_mid - (b_tag[1] + b_tag[3]) / 2.0
        tag_dy = min(float(stroke_main - b_tag[3]), tag_mid_dy)
        top_rel = min(float(b_main[1]), b_tag[1] + tag_dy)
        bot_rel = max(float(b_main[3]), b_tag[3] + tag_dy)
    else:
        font_tag = None
        stroke_tag = 0
        b_tag = (0, 0, 0, 0)
        w_tag = 0
        h_tag = 0
        inline_gap = 0
        tag_dy = 0.0
        total_w = w_main
        top_rel = float(b_main[1])
        bot_rel = float(b_main[3])

    return {
        "font_main": font_main,
        "stroke_main": stroke_main,
        "b_main": b_main,
        "w_main": w_main,
        "h_main": h_main,
        "cap_h": cap_h,
        "font_tag": font_tag,
        "stroke_tag": stroke_tag,
        "b_tag": b_tag,
        "w_tag": w_tag,
        "h_tag": h_tag,
        "inline_gap": inline_gap,
        "tag_dy": tag_dy,
        "total_w": total_w,
        "top_rel": top_rel,
        "bot_rel": bot_rel,
        "total_h": int(round(bot_rel - top_rel)),
    }


def _measure_line2(
    draw: Any,
    line2: str,
    font_path: Path,
    size2: int,
) -> dict[str, Any]:
    """Measure Line 2 ('VA: ...') anchored on baseline ('ls') with cap-height-scaled stroke."""
    font2 = ImageFont.truetype(str(font_path), size2)
    b_cap = draw.textbbox((0, 0), "H", font=font2, stroke_width=0, anchor="ls")
    cap_h = b_cap[3] - b_cap[1]
    stroke2 = max(4, int(round(cap_h * 0.19)))
    b2 = draw.textbbox((0, 0), line2, font=font2, stroke_width=stroke2, anchor="ls")
    return {
        "font": font2,
        "stroke": stroke2,
        "bbox": b2,
        "w": b2[2] - b2[0],
        "h": b2[3] - b2[1],
        "cap_h": cap_h,
    }


def render_draft_png(
    text: str,
    width: int,
    height: int,
    style: str,
    font_path: Path,
    dst_path: Path,
    va_text: str = "",
) -> None:
    """Render a 2x-supersampled Crunchyroll-style two-line (Name + VA:) draft PNG."""
    if not PIL_AVAILABLE:
        raise RuntimeError("Pillow is required for draft rendering. Install with: pip install Pillow")
    if not font_path.is_file():
        raise FileNotFoundError(f"Font file not found: {font_path}")

    scale = 2
    hi_w = width * scale
    hi_h = height * scale
    base_horiz_scale = 1.0

    canvas = Image.new("RGBA", (hi_w, hi_h), (0, 0, 0, 0))
    measure = ImageDraw.Draw(canvas)

    line1 = (text or "").strip() or "Unknown"
    line2 = f"VA: {va_text.strip()}" if va_text and va_text.strip() else ""

    tag_match = PAREN_SUFFIX_RE.search(line1)
    if tag_match and line1[: tag_match.start()].strip():
        main_part = line1[: tag_match.start()].strip()
        tag_part = f"({tag_match.group(1).strip()})"
    else:
        main_part = line1
        tag_part = ""

    if style == STYLE_PINK:
        fill_stops = DRAFT_PINK_FILL_STOPS
        stroke_l1_stops = DRAFT_PINK_STROKE_L1_STOPS
        stroke_l2_stops = DRAFT_PINK_STROKE_L2_STOPS
    else:
        fill_stops = DRAFT_GOLDEN_FILL_STOPS
        stroke_l1_stops = DRAFT_GOLDEN_STROKE_L1_STOPS
        stroke_l2_stops = DRAFT_GOLDEN_STROKE_L2_STOPS

    # Round 6A: lock Line 1 inner cap-height (~52px at 1x) at natural 1.0x width, squeezing only when needed
    max_w1 = int(hi_w * (0.93 if width <= 256 else 0.94))
    min_squeeze1 = 0.74
    size1 = _solve_font_size_for_cap_height(measure, font_path, hi_h * 0.40625, min_size=28)
    m1 = _measure_line1(measure, main_part, tag_part, font_path, size1)
    while size1 > 24:
        if m1["total_w"] * base_horiz_scale * min_squeeze1 <= max_w1:
            break
        size1 -= 2
        m1 = _measure_line1(measure, main_part, tag_part, font_path, size1)
    eff_w1 = m1["total_w"] * base_horiz_scale
    horiz_scale1 = base_horiz_scale * min(1.0, max_w1 / max(1.0, eff_w1))

    min_top1 = max(7.0, hi_h * 0.028)

    if line2:
        max_w2 = int(hi_w * (0.93 if width <= 256 else 0.94))
        min_squeeze2 = 0.72
        target_cap2 = min(hi_h * 0.15625, m1["cap_h"] * 0.39)
        size2 = _solve_font_size_for_cap_height(measure, font_path, target_cap2, min_size=18)
        m2 = _measure_line2(measure, line2, font_path, size2)
        while size2 > 16:
            if m2["w"] * base_horiz_scale * min_squeeze2 <= max_w2:
                break
            size2 -= 2
            m2 = _measure_line2(measure, line2, font_path, size2)

        baseline_y1 = float(int(round(hi_h * 0.468)))
        if baseline_y1 + m1["top_rel"] < min_top1:
            baseline_y1 = min_top1 - m1["top_rel"]

        min_gap = max(10.0, hi_h * 0.040)
        max_bot2 = hi_h - max(12.0, hi_h * 0.048)

        def _place_line2(cur_m2: dict[str, Any]) -> tuple[float, float]:
            b2_cur = cur_m2["bbox"]
            y1 = baseline_y1
            y2 = hi_h * 0.655 + cur_m2["stroke"] + cur_m2["cap_h"]
            if y2 + b2_cur[3] > max_bot2:
                y2 = max_bot2 - b2_cur[3]
            l1_bot = y1 + m1["bot_rel"]
            l2_top = y2 + b2_cur[1]
            if l2_top - l1_bot < min_gap:
                deficit = min_gap - (l2_top - l1_bot)
                push_down = min(deficit, max(0.0, max_bot2 - (y2 + b2_cur[3])))
                y2 += push_down
                deficit -= push_down
                if deficit > 0:
                    push_up = min(deficit, max(0.0, (y1 + m1["top_rel"]) - min_top1))
                    y1 -= push_up
            return y1, y2

        baseline_y1_adj, baseline_y2 = _place_line2(m2)
        while (baseline_y2 + m2["bbox"][1]) - (baseline_y1_adj + m1["bot_rel"]) < min_gap and size2 > 18:
            size2 -= 2
            m2 = _measure_line2(measure, line2, font_path, size2)
            baseline_y1_adj, baseline_y2 = _place_line2(m2)
        baseline_y1 = baseline_y1_adj

        eff_w2 = m2["w"] * base_horiz_scale
        horiz_scale2 = base_horiz_scale * min(1.0, max_w2 / max(1.0, eff_w2))

        buf_w1 = max(hi_w, int(m1["total_w"]) + 80)
        mask1_outer = Image.new("L", (buf_w1, hi_h), 0)
        mask1_inner = Image.new("L", (buf_w1, hi_h), 0)
        d1_out = ImageDraw.Draw(mask1_outer)
        d1_in = ImageDraw.Draw(mask1_inner)

        start_x1 = (buf_w1 - m1["total_w"]) / 2.0
        main_pos = (start_x1 - m1["b_main"][0], baseline_y1)
        d1_out.text(
            main_pos,
            main_part,
            font=m1["font_main"],
            fill=255,
            stroke_width=m1["stroke_main"],
            stroke_fill=255,
            anchor="ls",
        )
        d1_in.text(main_pos, main_part, font=m1["font_main"], fill=255, stroke_width=0, anchor="ls")

        if tag_part and m1["font_tag"] is not None:
            tag_x = start_x1 + m1["w_main"] + m1["inline_gap"] - m1["b_tag"][0]
            tag_y = baseline_y1 + m1["tag_dy"]
            d1_out.text(
                (tag_x, tag_y),
                tag_part,
                font=m1["font_tag"],
                fill=255,
                stroke_width=m1["stroke_tag"],
                stroke_fill=255,
                anchor="ls",
            )
            d1_in.text((tag_x, tag_y), tag_part, font=m1["font_tag"], fill=255, stroke_width=0, anchor="ls")

        line1_layer = _render_mask_styled_line(
            buf_size=(buf_w1, hi_h),
            mask_outer=mask1_outer,
            mask_inner=mask1_inner,
            fill_stops=fill_stops,
            solid_fill_rgb=None,
            stroke_stops=stroke_l1_stops,
            shadow_offset=(2, 4),
            shadow_blur=2.8,
            shadow_opacity=0.45,
            white_outer_glow=False,
            horiz_scale=horiz_scale1,
        )

        w2 = m2["w"]
        b2 = m2["bbox"]
        buf_w2 = max(hi_w, w2 + 120)
        mask2_outer = Image.new("L", (buf_w2, hi_h), 0)
        mask2_inner = Image.new("L", (buf_w2, hi_h), 0)
        d2_out = ImageDraw.Draw(mask2_outer)
        d2_in = ImageDraw.Draw(mask2_inner)
        pos2 = ((buf_w2 - w2) / 2.0 - b2[0], baseline_y2)
        d2_out.text(
            pos2,
            line2,
            font=m2["font"],
            fill=255,
            stroke_width=m2["stroke"],
            stroke_fill=255,
            anchor="ls",
        )
        d2_in.text(pos2, line2, font=m2["font"], fill=255, stroke_width=0, anchor="ls")

        glow_canvas = Image.new("RGBA", (hi_w, hi_h), (0, 0, 0, 0))
        dilated = mask2_outer.filter(ImageFilter.MaxFilter(size=9))
        glow_mask = dilated.filter(ImageFilter.GaussianBlur(radius=10.5))
        glow_mask = glow_mask.point(lambda a: min(255, int(round(a * (175.0 / 255.0)))))
        glow_layer = Image.new("RGBA", (buf_w2, hi_h), (255, 255, 255, 0))
        glow_layer.putalpha(glow_mask)
        if horiz_scale2 < 0.999:
            glow_layer = glow_layer.resize(
                (max(1, int(round(buf_w2 * horiz_scale2))), hi_h),
                Image.Resampling.LANCZOS,
            )
        _composite_centered_x(glow_canvas, glow_layer)
        glow_canvas.putalpha(_apply_edge_feather(glow_canvas.getchannel("A"), margin_px=4, ramp_px=10))

        line2_layer = _render_mask_styled_line(
            buf_size=(buf_w2, hi_h),
            mask_outer=mask2_outer,
            mask_inner=mask2_inner,
            fill_stops=None,
            solid_fill_rgb=(255, 255, 255),
            stroke_stops=stroke_l2_stops,
            shadow_offset=(0, 0),
            shadow_blur=0.0,
            shadow_opacity=0.0,
            white_outer_glow=False,
            horiz_scale=horiz_scale2,
        )

        canvas.alpha_composite(glow_canvas)
        _composite_centered_x(canvas, line1_layer)
        _composite_centered_x(canvas, line2_layer)
    else:
        buf_w1 = max(hi_w, int(m1["total_w"]) + 80)
        mask1_outer = Image.new("L", (buf_w1, hi_h), 0)
        mask1_inner = Image.new("L", (buf_w1, hi_h), 0)
        d1_out = ImageDraw.Draw(mask1_outer)
        d1_in = ImageDraw.Draw(mask1_inner)

        start_x1 = (buf_w1 - m1["total_w"]) / 2.0
        baseline_y1 = (hi_h - (m1["top_rel"] + m1["bot_rel"])) / 2.0 - hi_h * 0.01
        baseline_y1 = max(min_top1 - m1["top_rel"], min(hi_h - min_top1 - m1["bot_rel"], baseline_y1))
        main_pos = (start_x1 - m1["b_main"][0], baseline_y1)
        d1_out.text(
            main_pos,
            main_part,
            font=m1["font_main"],
            fill=255,
            stroke_width=m1["stroke_main"],
            stroke_fill=255,
            anchor="ls",
        )
        d1_in.text(main_pos, main_part, font=m1["font_main"], fill=255, stroke_width=0, anchor="ls")

        if tag_part and m1["font_tag"] is not None:
            tag_x = start_x1 + m1["w_main"] + m1["inline_gap"] - m1["b_tag"][0]
            tag_y = baseline_y1 + m1["tag_dy"]
            d1_out.text(
                (tag_x, tag_y),
                tag_part,
                font=m1["font_tag"],
                fill=255,
                stroke_width=m1["stroke_tag"],
                stroke_fill=255,
                anchor="ls",
            )
            d1_in.text((tag_x, tag_y), tag_part, font=m1["font_tag"], fill=255, stroke_width=0, anchor="ls")

        line1_layer = _render_mask_styled_line(
            buf_size=(buf_w1, hi_h),
            mask_outer=mask1_outer,
            mask_inner=mask1_inner,
            fill_stops=fill_stops,
            solid_fill_rgb=None,
            stroke_stops=stroke_l1_stops,
            shadow_offset=(2, 4),
            shadow_blur=2.8,
            shadow_opacity=0.45,
            white_outer_glow=False,
            horiz_scale=horiz_scale1,
        )
        _composite_centered_x(canvas, line1_layer)

    final_img = canvas.resize((width, height), Image.Resampling.LANCZOS)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    final_img.save(dst_path, format="PNG")
