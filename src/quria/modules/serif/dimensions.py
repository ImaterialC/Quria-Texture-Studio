"""Measure source ink independently of the JP canvas and classify safe exports."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

from PIL import Image

# Only isolated edge residue is removed. Antialiased pixels inside the visible
# bounds remain untouched, including faint accents and punctuation.
EDGE_ALPHA_THRESHOLD = 8


def visible_box(image: Image.Image):
    return image.getchannel("A").point(lambda a: 255 if a > EDGE_ALPHA_THRESHOLD else 0).getbbox()


def review_transform(image: Image.Image, target: tuple[int, int]):
    """Return (canvas, action, scale) or a concrete reason to request text.

    This function is deliberately separate from lossless measure/centered.
    It is also the deterministic recipe used by validation.
    """
    box = visible_box(image)
    if not box:
        return None, "EMPTY", 1.0
    raw = image.getchannel("A").getbbox()
    # A transparent gap must separate residue from the retained ink. This
    # protects faint antialiasing that is connected to real letterforms.
    if box != raw:
        a = image.getchannel("A")
        l, t, r, b = box
        rl, rt, rr, rb = raw
        separated = (
            (l == rl or any(a.crop((x, rt, x + 1, rb)).getbbox() is None for x in range(rl, l)))
            and (r == rr or any(a.crop((x, rt, x + 1, rb)).getbbox() is None for x in range(r, rr)))
            and (t == rt or any(a.crop((rl, y, rr, y + 1)).getbbox() is None for y in range(rt, t)))
            and (b == rb or any(a.crop((rl, y, rr, y + 1)).getbbox() is None for y in range(b, rb))))
        if not separated:
            box = raw
    ink = image.crop(box)
    cleaned = box != raw
    two = suspected_two_line(image.getchannel("A"))
    action = "EDGE_CLEANED" if cleaned else "WIDTH_SQUEEZE"
    if two:
        alpha = ink.getchannel("A")
        rows = [alpha.crop((0, y, ink.width, y + 1)).getextrema()[1] for y in range(ink.height)]
        # Prefer empty rows, allowing at most alpha 8 export residue at a gap.
        # All other pixels in each band retain their original alpha.
        gaps = [y for y, value in enumerate(rows) if value <= EDGE_ALPHA_THRESHOLD and ink.height * .25 <= y <= ink.height * .75]
        if not gaps:
            return None, "TWO_LINE_NEEDS_RERENDER", 1.0
        split = min(gaps, key=lambda y: (rows[y] != 0, abs(y - ink.height / 2)))
        bands = [ink.crop((0, 0, ink.width, split)), ink.crop((0, split + 1, ink.width, ink.height))]
        if any(not band.getchannel("A").getbbox() or suspected_two_line(band.getchannel("A")) for band in bands):
            return None, "TWO_LINE_NEEDS_RERENDER", 1.0
        bands = [band.crop(band.getchannel("A").getbbox()) for band in bands]
        height = max(b.height for b in bands)
        space = max(1, round(height * .25))
        ink = Image.new("RGBA", (sum(b.width for b in bands) + space, height))
        x = 0
        for band in bands:
            ink.paste(band, (x, (height - band.height) // 2))
            x += band.width + space
        action = "TWO_LINE_UNWRAPPED"
    if ink.height > target[1] - 4:
        return None, "HEIGHT_OVERFLOW" if ink.height > target[1] else "TIGHT_VERTICAL_MARGIN", 1.0
    scale = min(1.0, (target[0] - 4) / ink.width)
    if scale < .25:
        return None, "WIDTH_OVERFLOW", scale
    if scale < 1:
        ink = ink.resize((target[0] - 4, ink.height), Image.Resampling.LANCZOS)
    if not two and not cleaned and scale == 1:
        return None, "LOSSLESS_PAD", scale
    out = Image.new("RGBA", target)
    out.paste(ink, ((target[0] - ink.width) // 2, (target[1] - ink.height) // 2))
    return out, action, scale


def suspected_two_line(alpha: Image.Image) -> bool:
    """Only layout detection tolerates faint pixels. Never threshold a lossless crop."""
    ink = alpha.point(lambda a: int(a > 32)).tobytes()
    rows = [sum(ink[i:i + alpha.width]) for i in range(0, len(ink), alpha.width)]
    peak = max(rows, default=0)
    # Require sustained ink across the line, ignoring detached dots and accents.
    bands = 0
    for occupied, group in groupby(rows, key=lambda n: n > peak * 0.02):
        if occupied:
            band = list(group)
            if len(band) >= 8 and sum(band) >= 8 * max(4, peak * 0.1):
                bands += 1
    return bands >= 2


@dataclass(frozen=True)
class Fit:
    size: tuple[int, int]
    box: tuple[int, int, int, int]
    action: str
    two_line: bool
    scale: float = 1.0

    def offset(self, target: tuple[int, int]) -> tuple[int, int]:
        """Translation of source ink into the final canvas."""
        l, t, r, b = self.box
        w = round((r - l) * self.scale)
        return (target[0] - w) // 2 - l, (target[1] - (b - t)) // 2 - t


def measure(image: Image.Image, target: tuple[int, int]) -> Fit:
    alpha = image.getchannel("A")
    box = alpha.getbbox()
    if not box:
        return Fit(image.size, (0, 0, 0, 0), "EMPTY", False)
    l, t, r, b = box
    w, h = r - l, b - t
    W, H = target
    scale = 1.0
    if h > H or w > 4 * (W - 4):
        action = "DIMENSION_MISMATCH"
    elif h > H - 4:
        action = "INSUFFICIENT_MARGIN"
    elif w > W - 4:
        action = "SQUEEZE"
        scale = (W - 4) / w
    elif image.size == target and min(l, t, W - r, H - b) >= 2:
        action = "EXACT"
    elif image.width <= W and image.height <= H and image.size != target:
        action = "PAD"
    else:
        action = "REFRAME"
    return Fit(image.size, box, action, suspected_two_line(alpha), scale)


def read_rgba(path: Path) -> Image.Image:
    with Image.open(path) as image:
        return image.convert("RGBA")


def centered(image: Image.Image, fit: Fit, target: tuple[int, int]) -> Image.Image:
    if fit.two_line or fit.action not in {"PAD", "REFRAME", "SQUEEZE"}:
        raise ValueError("Ineligible Serif transform")
    ink = image.crop(fit.box)
    if fit.action == "SQUEEZE":
        ink = ink.resize((target[0] - 4, ink.height), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", target)
    dx, dy = fit.offset(target)
    out.paste(ink, (fit.box[0] + dx, fit.box[1] + dy))
    return out
