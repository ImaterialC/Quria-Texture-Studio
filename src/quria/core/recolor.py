"""2D (V, S) HSV LUT Pink <-> Golden recolor engine & transparent canvas padding."""

from __future__ import annotations

import colorsys
import math
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Optional

from quria.core.database import STYLE_GOLDEN, STYLE_MIXED, STYLE_PINK, STYLE_UNKNOWN

try:
    from PIL import Image

    PIL_AVAILABLE = True
except ImportError:
    Image = None  # type: ignore[assignment]
    PIL_AVAILABLE = False


LUT_V_BINS = 20
LUT_S_BINS = 16
ALIGN_MAX_SHIFT = 2
ALIGN_MIN_ALPHA_IOU = 0.80


@dataclass(frozen=True)
class PaletteCalibration:
    """Calibrated Pink <-> Golden HSV centers and directed 2D (V, S) LUTs."""

    pink_hue: float = 340.0
    pink_sat: float = 0.62
    pink_val: float = 0.92
    gold_hue: float = 42.0
    gold_sat: float = 0.72
    gold_val: float = 0.95
    pair_count: int = 0
    aligned_pair_count: int = 0
    v_bins: int = LUT_V_BINS
    s_bins: int = LUT_S_BINS
    populated_p2g_bins: int = 0
    populated_g2p_bins: int = 0
    pink_to_gold_lut: tuple[tuple[float, float, float, float], ...] = ()
    gold_to_pink_lut: tuple[tuple[float, float, float, float], ...] = ()


class InvalidPNGHeader(ValueError):
    def __init__(self, path: Path) -> None:
        super().__init__(f"Invalid PNG header: {path}")
        self.path = path


def read_png_dimensions(path: Path) -> tuple[int, int]:
    """Read (width, height) directly from a PNG IHDR chunk without Pillow."""
    with path.open("rb") as handle:
        header = handle.read(24)
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise InvalidPNGHeader(path)
    width, height = struct.unpack(">II", header[16:24])
    return int(width), int(height)


def _iter_image_pixels(rgba: Any):
    """Pillow 10..14 compatible pixel iterator avoiding Pillow 13 getdata() deprecation."""
    if hasattr(rgba, "get_flattened_data"):
        return rgba.get_flattened_data()
    return rgba.getdata()


def classify_png_palette(path: Path) -> tuple[str, int, int]:
    """Classify dominant opaque chromatic hue band (PINK, GOLDEN, MIXED, UNKNOWN)."""
    if not PIL_AVAILABLE:
        return STYLE_UNKNOWN, 0, 0
    try:
        with Image.open(path) as img:
            rgba = img.convert("RGBA")
            pink = 0
            gold = 0
            for red, green, blue, alpha in _iter_image_pixels(rgba):
                if alpha < 40:
                    continue
                hue, sat, val = colorsys.rgb_to_hsv(red / 255.0, green / 255.0, blue / 255.0)
                if sat < 0.22 or val < 0.20:
                    continue
                deg = hue * 360.0
                if deg >= 315.0 or deg <= 14.0:
                    pink += 1
                elif 18.0 <= deg <= 68.0:
                    gold += 1
            total = pink + gold
            if total < 10:
                return STYLE_UNKNOWN, pink, gold
            if pink / total >= 0.65:
                return STYLE_PINK, pink, gold
            if gold / total >= 0.65:
                return STYLE_GOLDEN, pink, gold
            return STYLE_MIXED, pink, gold
    except Exception:
        return STYLE_UNKNOWN, 0, 0


def _circular_mean_deg(angles_deg: Iterable[float]) -> float:
    sin_sum = 0.0
    cos_sum = 0.0
    count = 0
    for angle in angles_deg:
        rad = math.radians(angle)
        sin_sum += math.sin(rad)
        cos_sum += math.cos(rad)
        count += 1
    if count == 0:
        return 0.0
    return math.degrees(math.atan2(sin_sum / count, cos_sum / count)) % 360.0


def _hue_diff_deg(a: float, b: float) -> float:
    """Signed minimal angular difference (a - b) in [-180, 180)."""
    return (a - b + 180.0) % 360.0 - 180.0


def _is_neutral_shadow(sat: float, val: float) -> bool:
    """True for neutral gray drop-shadow pixels that must never be tinted."""
    return sat < 0.08 and val < 0.72


def _in_style_hue_band(deg: float, style: str, sat: float, val: float) -> bool:
    """Broad hue membership test supporting both saturated strokes and pale highlights."""
    if sat < 0.12 and val >= 0.72:
        if style == STYLE_PINK:
            return deg >= 255.0 or deg <= 55.0
        return 0.0 <= deg <= 115.0 or deg >= 340.0
    if style == STYLE_PINK:
        return deg >= 280.0 or deg <= 30.0
    return 8.0 <= deg <= 88.0


def _alpha_iou_for_shift(
    pa: bytes,
    ga: bytes,
    width: int,
    height: int,
    dx: int,
    dy: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    step: int = 1,
) -> float:
    """Compute IoU of opaque (alpha >= 128) pixels when gold is shifted by (dx, dy)."""
    inter = 0
    union = 0
    for y in range(y0, y1, step):
        gy = y + dy
        row_p = y * width
        valid_gy = 0 <= gy < height
        row_g = gy * width if valid_gy else 0
        for x in range(x0, x1, step):
            p_on = pa[row_p + x] >= 128
            gx = x + dx
            g_on = valid_gy and (0 <= gx < width) and (ga[row_g + gx] >= 128)
            if p_on or g_on:
                union += 1
                if p_on and g_on:
                    inter += 1
    return (inter / union) if union > 0 else 0.0


def _find_best_alpha_alignment(
    pink_rgba: Any,
    gold_rgba: Any,
    max_shift: int = ALIGN_MAX_SHIFT,
) -> tuple[float, int, int]:
    """Find small integer offset (dx, dy) in [-max_shift..max_shift] maximizing alpha IoU."""
    width, height = pink_rgba.size
    if gold_rgba.size != (width, height):
        return 0.0, 0, 0

    pa_img = pink_rgba.getchannel("A")
    ga_img = gold_rgba.getchannel("A")
    p_box = pa_img.point(lambda a: 255 if a >= 128 else 0).getbbox()
    g_box = ga_img.point(lambda a: 255 if a >= 128 else 0).getbbox()
    if p_box is None or g_box is None:
        return 0.0, 0, 0

    x0 = max(0, min(p_box[0], g_box[0]) - max_shift)
    y0 = max(0, min(p_box[1], g_box[1]) - max_shift)
    x1 = min(width, max(p_box[2], g_box[2]) + max_shift)
    y1 = min(height, max(p_box[3], g_box[3]) + max_shift)

    pa = pa_img.tobytes()
    ga = ga_img.tobytes()

    coarse_scores: list[tuple[float, int, int]] = []
    for dy in range(-max_shift, max_shift + 1):
        for dx in range(-max_shift, max_shift + 1):
            score = _alpha_iou_for_shift(pa, ga, width, height, dx, dy, x0, y0, x1, y1, step=2)
            coarse_scores.append((score, dx, dy))

    coarse_scores.sort(key=lambda item: item[0], reverse=True)
    best_iou = 0.0
    best_dx = 0
    best_dy = 0
    for _, dx, dy in coarse_scores[:4]:
        exact_iou = _alpha_iou_for_shift(pa, ga, width, height, dx, dy, x0, y0, x1, y1, step=1)
        if exact_iou > best_iou:
            best_iou = exact_iou
            best_dx = dx
            best_dy = dy

    return best_iou, best_dx, best_dy


def _finalize_2d_lut(
    accum: list[list[float]],
    v_bins: int,
    s_bins: int,
    fallback_hue: float,
    fallback_sat_ratio: float,
    fallback_val_ratio: float,
) -> tuple[tuple[tuple[float, float, float, float], ...], int]:
    """Finalize a (v_bins x s_bins) LUT and inverse-distance fill empty cells."""
    total = v_bins * s_bins
    populated: list[tuple[int, int, float, float, float, float]] = []
    grid: list[Optional[tuple[float, float, float, float]]] = [None] * total

    for idx in range(total):
        sum_cos, sum_sin, sum_s, sum_v, count = accum[idx]
        if count > 0.0:
            mag = math.hypot(sum_cos, sum_sin)
            if mag > 1e-9:
                cos_h = sum_cos / mag
                sin_h = sum_sin / mag
            else:
                rad = math.radians(fallback_hue)
                cos_h = math.cos(rad)
                sin_h = math.sin(rad)
            mean_s = max(0.0, min(1.0, sum_s / count))
            mean_v = max(0.0, min(1.0, sum_v / count))
            grid[idx] = (cos_h, sin_h, mean_s, mean_v)
            iv = idx // s_bins
            is_ = idx % s_bins
            populated.append((iv, is_, cos_h, sin_h, mean_s, mean_v))

    if not populated:
        rad = math.radians(fallback_hue)
        cos_f = math.cos(rad)
        sin_f = math.sin(rad)
        fallback_grid: list[tuple[float, float, float, float]] = []
        for iv in range(v_bins):
            vc = (iv + 0.5) / v_bins
            tv = max(0.0, min(1.0, vc * fallback_val_ratio))
            for is_ in range(s_bins):
                sc = (is_ + 0.5) / s_bins
                ts = max(0.0, min(1.0, sc * fallback_sat_ratio))
                fallback_grid.append((cos_f, sin_f, ts, tv))
        return tuple(fallback_grid), 0

    filled: list[tuple[float, float, float, float]] = []
    for iv in range(v_bins):
        for is_ in range(s_bins):
            idx = iv * s_bins + is_
            existing = grid[idx]
            if existing is not None:
                filled.append(existing)
                continue
            w_sum = 0.0
            c_sum = 0.0
            sn_sum = 0.0
            s_sum = 0.0
            v_sum = 0.0
            for pv, ps, pc, psn, p_sat, p_val in populated:
                dv = (iv - pv) / v_bins
                ds = (is_ - ps) / s_bins
                d2 = dv * dv + ds * ds + 1e-6
                w = 1.0 / (d2 * math.sqrt(d2))
                w_sum += w
                c_sum += w * pc
                sn_sum += w * psn
                s_sum += w * p_sat
                v_sum += w * p_val
            mag = math.hypot(c_sum, sn_sum)
            if mag > 1e-9:
                cos_h = c_sum / mag
                sin_h = sn_sum / mag
            else:
                rad = math.radians(fallback_hue)
                cos_h = math.cos(rad)
                sin_h = math.sin(rad)
            filled.append(
                (
                    cos_h,
                    sin_h,
                    max(0.0, min(1.0, s_sum / w_sum)),
                    max(0.0, min(1.0, v_sum / w_sum)),
                )
            )

    return tuple(filled), len(populated)


def _lookup_2d_lut(
    lut: tuple[tuple[float, float, float, float], ...],
    v_bins: int,
    s_bins: int,
    val: float,
    sat: float,
) -> tuple[float, float, float]:
    """Bilinearly sample (hue_deg, sat, val) from a 2D (V, S) LUT."""
    fv = max(0.0, min(v_bins - 1.0, val * v_bins - 0.5))
    fs = max(0.0, min(s_bins - 1.0, sat * s_bins - 0.5))
    v0 = int(math.floor(fv))
    s0 = int(math.floor(fs))
    v1 = min(v_bins - 1, v0 + 1)
    s1 = min(s_bins - 1, s0 + 1)
    tv = fv - v0
    ts = fs - s0

    w00 = (1.0 - tv) * (1.0 - ts)
    w01 = (1.0 - tv) * ts
    w10 = tv * (1.0 - ts)
    w11 = tv * ts

    c00, sn00, s00, v00 = lut[v0 * s_bins + s0]
    c01, sn01, s01, v01 = lut[v0 * s_bins + s1]
    c10, sn10, s10, v10 = lut[v1 * s_bins + s0]
    c11, sn11, s11, v11 = lut[v1 * s_bins + s1]

    cos_h = w00 * c00 + w01 * c01 + w10 * c10 + w11 * c11
    sin_h = w00 * sn00 + w01 * sn01 + w10 * sn10 + w11 * sn11
    out_h = math.degrees(math.atan2(sin_h, cos_h)) % 360.0
    out_s = max(0.0, min(1.0, w00 * s00 + w01 * s01 + w10 * s10 + w11 * s11))
    out_v = max(0.0, min(1.0, w00 * v00 + w01 * v01 + w10 * v10 + w11 * v11))
    return out_h, out_s, out_v


def calibrate_recolor_profile(
    templates_by_char: dict[str, dict[str, list[Any]]],
    reference_provenances: tuple[str, ...] = ("Global", "Crunchyroll"),
) -> PaletteCalibration:
    """Train directed 2D (V, S) Pink <-> Golden LUTs from pixel-aligned Global pairs."""
    v_bins = LUT_V_BINS
    s_bins = LUT_S_BINS

    if not PIL_AVAILABLE:
        p2g, _ = _finalize_2d_lut([[0.0] * 5 for _ in range(v_bins * s_bins)], v_bins, s_bins, 42.0, 1.10, 1.03)
        g2p, _ = _finalize_2d_lut([[0.0] * 5 for _ in range(v_bins * s_bins)], v_bins, s_bins, 340.0, 0.90, 0.97)
        return PaletteCalibration(pink_to_gold_lut=p2g, gold_to_pink_lut=g2p)

    p2g_accum: list[list[float]] = [[0.0, 0.0, 0.0, 0.0, 0.0] for _ in range(v_bins * s_bins)]
    g2p_accum: list[list[float]] = [[0.0, 0.0, 0.0, 0.0, 0.0] for _ in range(v_bins * s_bins)]

    pink_hues: list[float] = []
    pink_sats: list[float] = []
    pink_vals: list[float] = []
    gold_hues: list[float] = []
    gold_sats: list[float] = []
    gold_vals: list[float] = []
    pair_count = 0
    aligned_pair_count = 0
    allowed_prov = {p.casefold() for p in reference_provenances}

    for style_map in templates_by_char.values():
        pink_assets = [a for a in style_map.get(STYLE_PINK, []) if a.provenance.casefold() in allowed_prov]
        gold_assets = [a for a in style_map.get(STYLE_GOLDEN, []) if a.provenance.casefold() in allowed_prov]
        if not pink_assets or not gold_assets:
            continue

        same_dim_pairs = [
            (p_asset, g_asset)
            for p_asset in pink_assets
            for g_asset in gold_assets
            if (p_asset.width, p_asset.height) == (g_asset.width, g_asset.height)
        ]
        if not same_dim_pairs:
            continue
        pair_count += 1

        best_candidate: Optional[tuple[float, int, int, Any, Any]] = None
        for p_asset, g_asset in same_dim_pairs:
            with Image.open(p_asset.path) as pi, Image.open(g_asset.path) as gi:
                p_rgba = pi.convert("RGBA")
                g_rgba = gi.convert("RGBA")
                iou, dx, dy = _find_best_alpha_alignment(p_rgba, g_rgba, max_shift=ALIGN_MAX_SHIFT)
            if best_candidate is None or iou > best_candidate[0]:
                best_candidate = (iou, dx, dy, p_asset, g_asset)

        if best_candidate is None or best_candidate[0] < ALIGN_MIN_ALPHA_IOU:
            continue

        _, best_dx, best_dy, best_p, best_g = best_candidate
        aligned_pair_count += 1

        with Image.open(best_p.path) as pi, Image.open(best_g.path) as gi:
            p_rgba = pi.convert("RGBA")
            g_rgba = gi.convert("RGBA")
            width, height = p_rgba.size
            p_bytes = p_rgba.tobytes()
            g_bytes = g_rgba.tobytes()

        for y in range(height):
            gy = y + best_dy
            if gy < 0 or gy >= height:
                continue
            p_row = y * width * 4
            g_row = gy * width * 4
            for x in range(width):
                gx = x + best_dx
                if gx < 0 or gx >= width:
                    continue
                po = p_row + x * 4
                pa = p_bytes[po + 3]
                if pa < 180:
                    continue
                go = g_row + gx * 4
                ga = g_bytes[go + 3]
                if ga < 180:
                    continue

                pr, pg, pb = p_bytes[po], p_bytes[po + 1], p_bytes[po + 2]
                gr, gg, gb = g_bytes[go], g_bytes[go + 1], g_bytes[go + 2]

                ph, ps, pv = colorsys.rgb_to_hsv(pr / 255.0, pg / 255.0, pb / 255.0)
                gh, gs, gv = colorsys.rgb_to_hsv(gr / 255.0, gg / 255.0, gb / 255.0)
                p_deg = ph * 360.0
                g_deg = gh * 360.0

                if ps >= 0.012 and not _is_neutral_shadow(ps, pv):
                    if _in_style_hue_band(p_deg, STYLE_PINK, ps, pv) and (
                        gs < 0.05 or _in_style_hue_band(g_deg, STYLE_GOLDEN, gs, gv)
                    ):
                        iv = min(v_bins - 1, max(0, int(pv * v_bins)))
                        is_ = min(s_bins - 1, max(0, int(ps * s_bins)))
                        cell = p2g_accum[iv * s_bins + is_]
                        g_rad = math.radians(g_deg)
                        cell[0] += math.cos(g_rad)
                        cell[1] += math.sin(g_rad)
                        cell[2] += gs
                        cell[3] += gv
                        cell[4] += 1.0
                        if ps >= 0.22 and pv >= 0.20:
                            pink_hues.append(p_deg)
                            pink_sats.append(ps)
                            pink_vals.append(pv)

                if gs >= 0.012 and not _is_neutral_shadow(gs, gv):
                    if _in_style_hue_band(g_deg, STYLE_GOLDEN, gs, gv) and (
                        ps < 0.05 or _in_style_hue_band(p_deg, STYLE_PINK, ps, pv)
                    ):
                        iv = min(v_bins - 1, max(0, int(gv * v_bins)))
                        is_ = min(s_bins - 1, max(0, int(gs * s_bins)))
                        cell = g2p_accum[iv * s_bins + is_]
                        p_rad = math.radians(p_deg)
                        cell[0] += math.cos(p_rad)
                        cell[1] += math.sin(p_rad)
                        cell[2] += ps
                        cell[3] += pv
                        cell[4] += 1.0
                        if gs >= 0.22 and gv >= 0.20:
                            gold_hues.append(g_deg)
                            gold_sats.append(gs)
                            gold_vals.append(gv)

    pink_hue = _circular_mean_deg(pink_hues) if pink_hues else 340.0
    pink_sat = (sum(pink_sats) / len(pink_sats)) if pink_sats else 0.62
    pink_val = (sum(pink_vals) / len(pink_vals)) if pink_vals else 0.92
    gold_hue = _circular_mean_deg(gold_hues) if gold_hues else 42.0
    gold_sat = (sum(gold_sats) / len(gold_sats)) if gold_sats else 0.72
    gold_val = (sum(gold_vals) / len(gold_vals)) if gold_vals else 0.95

    p2g_sat_ratio = max(0.75, min(1.35, gold_sat / max(pink_sat, 0.05)))
    p2g_val_ratio = max(0.85, min(1.15, gold_val / max(pink_val, 0.05)))
    g2p_sat_ratio = max(0.75, min(1.35, pink_sat / max(gold_sat, 0.05)))
    g2p_val_ratio = max(0.85, min(1.15, pink_val / max(gold_val, 0.05)))

    p2g_lut, p2g_pop = _finalize_2d_lut(
        p2g_accum, v_bins, s_bins, gold_hue, p2g_sat_ratio, p2g_val_ratio
    )
    g2p_lut, g2p_pop = _finalize_2d_lut(
        g2p_accum, v_bins, s_bins, pink_hue, g2p_sat_ratio, g2p_val_ratio
    )

    return PaletteCalibration(
        pink_hue=pink_hue,
        pink_sat=pink_sat,
        pink_val=pink_val,
        gold_hue=gold_hue,
        gold_sat=gold_sat,
        gold_val=gold_val,
        pair_count=pair_count,
        aligned_pair_count=aligned_pair_count,
        v_bins=v_bins,
        s_bins=s_bins,
        populated_p2g_bins=p2g_pop,
        populated_g2p_bins=g2p_pop,
        pink_to_gold_lut=p2g_lut,
        gold_to_pink_lut=g2p_lut,
    )


def can_pad_canvas(
    src_size: tuple[int, int],
    dst_size: tuple[int, int],
) -> Optional[tuple[int, int]]:
    """Return centering offset (dx, dy) if src_size can be padded cleanly to dst_size."""
    src_w, src_h = src_size
    dst_w, dst_h = dst_size
    if src_w < dst_w and src_h == dst_h and (dst_w - src_w) % 2 == 0:
        return ((dst_w - src_w) // 2, 0)
    return None


def pad_rgba_image(
    rgba_img: Any,
    target_size: tuple[int, int],
    offset: tuple[int, int],
) -> Any:
    """Place an RGBA image onto a larger transparent RGBA canvas with zero resampling."""
    canvas = Image.new("RGBA", target_size, (0, 0, 0, 0))
    canvas.paste(rgba_img, offset)
    return canvas


def pad_png_canvas(
    src_path: Path,
    dst_path: Path,
    target_size: tuple[int, int],
    offset: tuple[int, int],
) -> None:
    """Center an untouched EN PNG onto a larger transparent RGBA canvas."""
    if not PIL_AVAILABLE:
        raise RuntimeError("Pillow is required for canvas padding. Install with: pip install Pillow")
    with Image.open(src_path) as img:
        rgba = img.convert("RGBA")
        padded = pad_rgba_image(rgba, target_size, offset)
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        padded.save(dst_path, format="PNG")


def recolor_png(
    src_path: Path,
    dst_path: Path,
    src_style: str,
    dst_style: str,
    calibration: PaletteCalibration,
    pad_target_size: Optional[tuple[int, int]] = None,
    pad_offset: Optional[tuple[int, int]] = None,
) -> None:
    """Recolor a Pink <-> Golden nameplate using the directed 2D (V, S) LUT."""
    if not PIL_AVAILABLE:
        raise RuntimeError("Pillow is required for --recolor. Install with: pip install Pillow")
    if {src_style, dst_style} != {STYLE_PINK, STYLE_GOLDEN}:
        raise ValueError(f"Unsupported recolor transition: {src_style} -> {dst_style}")

    v_bins = calibration.v_bins or LUT_V_BINS
    s_bins = calibration.s_bins or LUT_S_BINS

    if src_style == STYLE_PINK:
        src_h = calibration.pink_hue
        lut = calibration.pink_to_gold_lut
        if not lut:
            lut, _ = _finalize_2d_lut(
                [[0.0] * 5 for _ in range(v_bins * s_bins)],
                v_bins,
                s_bins,
                calibration.gold_hue,
                max(0.75, min(1.35, calibration.gold_sat / max(calibration.pink_sat, 0.05))),
                max(0.85, min(1.15, calibration.gold_val / max(calibration.pink_val, 0.05))),
            )
    else:
        src_h = calibration.gold_hue
        lut = calibration.gold_to_pink_lut
        if not lut:
            lut, _ = _finalize_2d_lut(
                [[0.0] * 5 for _ in range(v_bins * s_bins)],
                v_bins,
                s_bins,
                calibration.pink_hue,
                max(0.75, min(1.35, calibration.pink_sat / max(calibration.gold_sat, 0.05))),
                max(0.85, min(1.15, calibration.pink_val / max(calibration.gold_val, 0.05))),
            )

    with Image.open(src_path) as img:
        rgba = img.convert("RGBA")
        pixels = list(_iter_image_pixels(rgba))
        recolored: list[tuple[int, int, int, int]] = []

        for red, green, blue, alpha in pixels:
            if alpha == 0:
                recolored.append((red, green, blue, alpha))
                continue

            hue, sat, val = colorsys.rgb_to_hsv(red / 255.0, green / 255.0, blue / 255.0)
            if sat < 0.012 or _is_neutral_shadow(sat, val):
                recolored.append((red, green, blue, alpha))
                continue

            sat_weight = (sat - 0.012) / (0.05 - 0.012) if sat < 0.05 else 1.0
            deg = hue * 360.0
            abs_delta = abs(_hue_diff_deg(deg, src_h))

            if sat < 0.12 and val >= 0.72:
                if abs_delta <= 68.0:
                    hue_weight = 1.0
                elif abs_delta < 98.0:
                    hue_weight = (98.0 - abs_delta) / 30.0
                else:
                    recolored.append((red, green, blue, alpha))
                    continue
            else:
                if abs_delta <= 48.0:
                    hue_weight = 1.0
                elif abs_delta < 72.0:
                    hue_weight = (72.0 - abs_delta) / 24.0
                else:
                    recolored.append((red, green, blue, alpha))
                    continue

            weight = sat_weight * hue_weight
            if weight <= 0.0:
                recolored.append((red, green, blue, alpha))
                continue

            lut_h, lut_s, lut_v = _lookup_2d_lut(lut, v_bins, s_bins, val, sat)
            nr_f, ng_f, nb_f = colorsys.hsv_to_rgb(lut_h / 360.0, lut_s, lut_v)
            tr, tg, tb = nr_f * 255.0, ng_f * 255.0, nb_f * 255.0

            if weight >= 0.999:
                out_r, out_g, out_b = int(round(tr)), int(round(tg)), int(round(tb))
            else:
                out_r = int(round(red + (tr - red) * weight))
                out_g = int(round(green + (tg - green) * weight))
                out_b = int(round(blue + (tb - blue) * weight))

            recolored.append(
                (
                    max(0, min(255, out_r)),
                    max(0, min(255, out_g)),
                    max(0, min(255, out_b)),
                    alpha,
                )
            )

        out = Image.new("RGBA", rgba.size)
        out.putdata(recolored)
        if pad_target_size is not None and pad_offset is not None:
            out = pad_rgba_image(out, pad_target_size, pad_offset)
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        out.save(dst_path, format="PNG")
