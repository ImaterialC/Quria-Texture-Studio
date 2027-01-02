"""Render the English line against each JP banner's visible bounds."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

from quria.core.typography import find_missing_glyphs, resolve_draft_font

SIZE = (512, 128)
SCALE = 3


def caravan_font(explicit: Path | None) -> Path | None:
    if explicit:
        return explicit
    for name in ("HelveticaRoundedLTStd-Black.otf", "ariblk.ttf", "ARLRDBD.TTF"):
        candidate = Path("C:/Windows/Fonts") / name
        if candidate.is_file():
            return candidate
    return resolve_draft_font()


def _lettering(text: str, path: Path) -> Image.Image:
    if not text.isprintable() or len(text) > 80:
        raise ValueError("Expected a short single line")
    missing = find_missing_glyphs(text, path, fallback_fonts=())
    if missing:
        raise ValueError(f"Missing glyphs in {path.name}: {''.join(missing)}")
    em = 80 * SCALE
    font = ImageFont.truetype(str(path), em)
    advances = [round(font.getlength(c)) + 2 * SCALE for c in text]
    line = Image.new("L", (sum(advances) + 2 * em, 3 * em))
    x = em
    for i, (char, advance) in enumerate(zip(text, advances)):
        if not char.isspace():
            glyph = Image.new("L", (advance + em, 2 * em))
            ImageDraw.Draw(glyph).text(
                (em // 2, 5 * em // 4), char, font=font, anchor="ls",
                fill=255, stroke_width=2,
            )
            tilt = (5, -2, 2, -4, 1, 3)[i % 6]
            glyph = glyph.rotate(tilt, Image.Resampling.BICUBIC)
            xy = (x - em // 2, em // 2 + (i % 3 - 1) * SCALE)
            box = (*xy, xy[0] + glyph.width, xy[1] + glyph.height)
            line.paste(ImageChops.lighter(line.crop(box), glyph), xy)
        x += advance
    return line.crop(line.getbbox())


def _outline(mask: Image.Image, radius: int) -> Image.Image:
    # Approximate a disk by four line segments. The padded mask keeps offsets
    # inside the canvas even at the full combined brown and white radius.
    diagonal = round(radius * 0.293)
    axis = radius - 2 * diagonal
    for dx, dy, length in ((1, 0, axis), (0, 1, axis), (1, 1, diagonal), (1, -1, diagonal)):
        step = 1
        while length:
            delta = min(step, length)
            pos = ImageChops.offset(mask, dx * delta, dy * delta)
            neg = ImageChops.offset(mask, -dx * delta, -dy * delta)
            mask = ImageChops.lighter(mask, ImageChops.lighter(pos, neg))
            length -= delta
            step *= 2
    return mask


def render(jp: Image.Image, text: str, font: Path) -> Image.Image:
    if jp.size != SIZE or "A" not in jp.getbands():
        raise ValueError("Expected a transparent 512 × 128 JP banner")
    bounds = jp.getchannel("A").point(lambda a: 255 if a > 128 else 0).getbbox()
    if not bounds:
        raise ValueError("JP banner has no visible lettering")
    left, top, right, bottom = bounds
    ink = _lettering(text, font)
    height = min(69, max(48, bottom - top - 32))
    width = min(466, round(height * ink.width / ink.height))
    height = min(height, max(43, round(width * ink.height / ink.width * 1.45)))
    x = max(22, min(490 - width, (left + right - width) // 2))
    y = max(20, min(104 - height, bottom - 16 - height))
    size = (SIZE[0] * SCALE, SIZE[1] * SCALE)
    mask = Image.new("L", size)
    mask.paste(ink.resize((width * SCALE, height * SCALE), Image.Resampling.LANCZOS),
               (x * SCALE, y * SCALE))
    brown = _outline(mask, 10 * SCALE)
    white = _outline(brown, 6 * SCALE)
    result = Image.new("RGBA", size)
    result.paste((0, 0, 0, 88), (0, 0, *size), ImageChops.offset(white, 0, 6 * SCALE))
    result.paste("white", (0, 0, *size), white)
    for layer, start, end in (
        (brown, (123, 85, 0), (115, 60, 0)),
        (mask, (255, 249, 130), (255, 132, 0)),
    ):
        gradient = Image.new("RGB", (1, size[1]))
        for row in range(size[1]):
            t = min(1.0, max(0.0, (row / SCALE - y) / height))
            gradient.putpixel((0, row), tuple(round(a + (b - a) * t) for a, b in zip(start, end)))
        result.paste(gradient.resize(size), mask=layer)
    return result.resize(SIZE, Image.Resampling.LANCZOS)
