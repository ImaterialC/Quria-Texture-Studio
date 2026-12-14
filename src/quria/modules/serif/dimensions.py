"""Measure source ink independently of the JP canvas and classify safe exports."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

from PIL import Image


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
    if h > H or w > 2 * (W - 4):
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
