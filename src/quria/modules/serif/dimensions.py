"""Measure Serif ink, preserve lossless exports, and reproduce review transforms."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby
from pathlib import Path
from typing import Any

from PIL import Image

EDGE_ALPHA_THRESHOLD = 8
MIN_WIDTH_SQUASH = 0.10
MIN_HEIGHT_RATIO = 0.50


def visible_box(image: Image.Image):
    return image.getchannel("A").point(lambda a: 255 if a > EDGE_ALPHA_THRESHOLD else 0).getbbox()


def suspected_two_line(alpha: Image.Image) -> bool:
    """Only layout detection tolerates faint pixels. Never threshold a lossless crop."""
    ink = alpha.point(lambda a: int(a > 32)).tobytes()
    rows = [sum(ink[i:i + alpha.width]) for i in range(0, len(ink), alpha.width)]
    peak = max(rows, default=0)
    bands = 0
    for occupied, group in groupby(rows, key=lambda n: n > peak * 0.02):
        if occupied:
            band = list(group)
            if len(band) >= 8 and sum(band) >= 8 * max(4, peak * 0.1):
                bands += 1
    return bands >= 2


def _review_ink(image: Image.Image) -> tuple[Image.Image | None, bool, bool]:
    """Return cropped ink, isolated-residue cleanup flag, and two-line flag."""
    box = visible_box(image)
    raw = image.getchannel("A").getbbox()
    if not box or not raw:
        return None, False, False
    cleaned = box != raw
    if cleaned:
        a = image.getchannel("A")
        l, t, r, b = box
        rl, rt, rr, rb = raw
        left_gap = l == rl or (l - rl > 1 and a.crop((rl + 1, rt, l, rb)).getbbox() is None)
        right_gap = r == rr or (rr - r > 1 and a.crop((r, rt, rr - 1, rb)).getbbox() is None)
        top_gap = t == rt or (t - rt > 1 and a.crop((rl, rt + 1, rr, t)).getbbox() is None)
        bottom_gap = b == rb or (rb - b > 1 and a.crop((rl, b, rr, rb - 1)).getbbox() is None)
        separated = left_gap and right_gap and top_gap and bottom_gap
        if not separated:
            box = raw
            cleaned = False
    return image.crop(box), cleaned, suspected_two_line(image.getchannel("A"))


def _normalized_row_alpha_profile(band: Image.Image) -> list[float]:
    """Return each row's alpha sum normalized by the band's strongest row."""
    alpha = band.getchannel("A")
    pixels = alpha.load()
    row_sums = [
        sum(pixels[x, y] for x in range(alpha.width))
        for y in range(alpha.height)
    ]
    peak = max(row_sums, default=0)
    return [value / peak for value in row_sums] if peak else [0.0] * len(row_sums)


def _baseline_alignment_offset(band1: Image.Image, band2: Image.Image) -> int:
    """Find band2's vertical offset by normalized horizontal row-alpha correlation."""
    profile1 = _normalized_row_alpha_profile(band1)
    profile2 = _normalized_row_alpha_profile(band2)
    max_shift = max(len(profile1), len(profile2)) // 2

    def overlap_score(dy: int) -> float:
        # Samples outside either band's vertical extent contribute zero.
        return sum(
            value1 * profile2[y - dy]
            for y, value1 in enumerate(profile1)
            if 0 <= y - dy < len(profile2)
        )

    return max(
        range(-max_shift, max_shift + 1),
        key=lambda dy: (overlap_score(dy), -abs(dy), dy >= 0),
    )


def fit_ink_to_canvas(ink: Image.Image, target: tuple[int, int]) -> tuple[Image.Image, dict[str, Any]]:
    """Apply the deterministic full-height, width-squash, uniform-scale waterfall."""
    if ink.width <= 0 or ink.height <= 0:
        raise ValueError("Cannot fit empty Serif ink.")
    jp_w, jp_h = target
    w_full = ink.width * (jp_h / ink.height)

    if w_full <= jp_w:
        height_ratio = 1.0
        scale_x = 1.0
    elif w_full <= 10 * jp_w:
        height_ratio = 1.0
        scale_x = jp_w / w_full
    elif w_full <= 20 * jp_w:
        height_ratio = (10 * jp_w) / w_full
        scale_x = MIN_WIDTH_SQUASH
    else:
        height_ratio = MIN_HEIGHT_RATIO
        scale_x = jp_w / (w_full * MIN_HEIGHT_RATIO)

    final_h = max(1, round(jp_h * height_ratio))
    proportional_scale = final_h / ink.height
    proportional_w = max(1, round(ink.width * proportional_scale))
    scaled = ink.resize((proportional_w, final_h), Image.Resampling.LANCZOS)
    final_w = proportional_w if w_full <= jp_w else jp_w
    if final_w != scaled.width:
        scaled = scaled.resize((final_w, final_h), Image.Resampling.LANCZOS)

    canvas = Image.new(ink.mode, target)
    canvas.paste(scaled, ((jp_w - final_w) // 2, (jp_h - final_h) // 2))
    metrics = {
        "scale_x": float(scale_x),
        "resize_scale": float(proportional_scale),
        "height_ratio": final_h / jp_h,
        "limit_exceeded": bool(w_full > 20 * jp_w),
        "w_full": float(w_full),
        "final_height": final_h,
    }
    return canvas, metrics


@dataclass(frozen=True)
class ReviewTransform:
    image: Image.Image | None
    action: str
    scale_x: float
    resize_scale: float = 1.0
    height_ratio: float = 1.0
    limit_exceeded: bool = False


def review_transform_details(image: Image.Image, target: tuple[int, int]) -> ReviewTransform:
    """Return the exact reproducible proposal and all three fit metrics."""
    ink, cleaned, two = _review_ink(image)
    if ink is None:
        return ReviewTransform(None, "EMPTY", 1.0)
    unwrapped = False
    if two:
        alpha = ink.getchannel("A")
        rows = [alpha.crop((0, y, ink.width, y + 1)).getextrema()[1] for y in range(ink.height)]
        gaps = [
            y for y, value in enumerate(rows)
            if value <= EDGE_ALPHA_THRESHOLD and ink.height * 0.25 <= y <= ink.height * 0.75
        ]
        if gaps:
            split = min(gaps, key=lambda y: (rows[y] != 0, abs(y - ink.height / 2)))
            bands = [
                ink.crop((0, 0, ink.width, split)),
                ink.crop((0, split + 1, ink.width, ink.height)),
            ]
            valid_bands = all(
                band.getchannel("A").getbbox() and not suspected_two_line(band.getchannel("A"))
                for band in bands
            )
            if valid_bands:
                bands = [band.crop(band.getchannel("A").getbbox()) for band in bands]
                band1, band2 = bands
                dy = _baseline_alignment_offset(band1, band2)
                y1 = max(0, -dy)
                y2 = max(0, dy)
                stitched_h = max(y1 + band1.height, y2 + band2.height)
                gap = max(2, round(stitched_h * 0.30))
                stitched = Image.new(
                    "RGBA",
                    (band1.width + gap + band2.width, stitched_h),
                )
                stitched.paste(band1, (0, y1))
                stitched.paste(band2, (band1.width + gap, y2))
                ink = stitched
                unwrapped = True
        if not unwrapped and ink.width * (target[1] / ink.height) <= 20 * target[0]:
            return ReviewTransform(None, "TWO_LINE_NEEDS_RERENDER", 1.0)
        # If an unwrappable original is already beyond Stage 3, keep a scaled
        # original-layout visual proposal instead of returning an empty preview.

    output, metrics = fit_ink_to_canvas(ink, target)
    if metrics["limit_exceeded"]:
        action = "OVER_LIMIT_PROPOSAL"
    elif unwrapped:
        action = "TWO_LINE_UNWRAPPED"
    elif cleaned:
        action = "EDGE_CLEANED"
    elif metrics["scale_x"] < 1.0:
        action = "WIDTH_SQUEEZE"
    elif metrics["resize_scale"] > 1.000001:
        action = "ENLARGED"
    elif metrics["resize_scale"] < 0.999999:
        action = "RESIZED"
    else:
        action = "REFRAME_REVIEW"
    return ReviewTransform(
        output, action, metrics["scale_x"], metrics["resize_scale"],
        metrics["height_ratio"], metrics["limit_exceeded"],
    )


def review_transform(image: Image.Image, target: tuple[int, int]):
    """Compatibility wrapper returning (canvas, action, width-squash factor)."""
    result = review_transform_details(image, target)
    return result.image, result.action, result.scale_x


@dataclass(frozen=True)
class Fit:
    size: tuple[int, int]
    box: tuple[int, int, int, int]
    action: str
    two_line: bool
    scale: float = 1.0

    def offset(self, target: tuple[int, int]) -> tuple[int, int]:
        if self.action == "PAD":
            return (target[0] - self.size[0]) // 2, 0
        l, t, r, b = self.box
        w, h = r - l, b - t
        return (target[0] - w) // 2 - l, (target[1] - h) // 2 - t


def measure(image: Image.Image, target: tuple[int, int]) -> Fit:
    """Classify only strict lossless Global candidates; all other shapes are review transforms."""
    alpha = image.getchannel("A")
    box = alpha.getbbox()
    if not box:
        return Fit(image.size, (0, 0, 0, 0), "EMPTY", False)
    l, t, r, b = box
    ink_w, ink_h = r - l, b - t
    jp_w, jp_h = target
    two = suspected_two_line(alpha)
    if image.size == target and not two:
        action, scale = "EXACT", 1.0
    elif image.height == jp_h and not two and image.width < jp_w:
        action, scale = "PAD", 1.0
    elif image.height == jp_h and not two and image.width > jp_w and ink_w <= jp_w and ink_h <= jp_h:
        action, scale = "REFRAME", 1.0
    elif image.height == jp_h and not two and ink_w > jp_w:
        action, scale = "SQUEEZE", jp_w / ink_w
    else:
        action, scale = "DIMENSION_MISMATCH", 1.0
    return Fit(image.size, box, action, two, scale)


def read_rgba(path: Path) -> Image.Image:
    with Image.open(path) as image:
        return image.convert("RGBA")


def centered(image: Image.Image, fit: Fit, target: tuple[int, int]) -> Image.Image:
    """Losslessly center a smaller canvas or trim transparent excess around raw ink."""
    if fit.two_line or fit.action not in {"PAD", "REFRAME"}:
        raise ValueError("Ineligible Serif lossless transform")
    out = Image.new("RGBA", target)
    if fit.action == "PAD":
        out.paste(image.convert("RGBA"), ((target[0] - image.width) // 2, 0))
        return out
    ink = image.crop(fit.box).convert("RGBA")
    out.paste(ink, ((target[0] - ink.width) // 2, (target[1] - ink.height) // 2))
    return out
