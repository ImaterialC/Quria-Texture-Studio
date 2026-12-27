"""Manga OCR adapter. Also runs directly in an OCR venv without Quria installed."""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable, Iterator
from contextlib import redirect_stdout
from itertools import pairwise
from pathlib import Path

from PIL import Image, ImageOps


def prepare_banner(path: Path) -> Iterator[Image.Image]:
    """Use alpha as ink, then split long banners at whitespace before ViT padding."""
    with Image.open(path) as image:
        alpha = image.convert("RGBA").getchannel("A")
    box = alpha.getbbox()
    if not box:
        raise ValueError("Blank transparent banner")
    ink = alpha.crop(box)
    if ink.height < 64:
        width = max(1, round(ink.width * 64 / ink.height))
        ink = ink.resize((width, 64), Image.Resampling.LANCZOS)
    strip = ImageOps.invert(ink)
    w, h = strip.size
    cuts = [0]
    if w > 6 * h:
        pixels = strip.load()
        gaps = "".join(" " if all(pixels[x, y] >= 245 for y in range(h)) else "#" for x in range(w))
        runs = [((m.start() + m.end()) // 2, len(m[0])) for m in re.finditer(" +", gaps)]
        target = int(h * 4.8)
        while w - cuts[-1] > 6 * h:
            start = cuts[-1]
            options = [(x, length) for x, length in runs
                       if start + int(target * .55) <= x <= min(w - h, start + int(target * 1.25))]
            if not options:
                break
            cut, _ = max(options, key=lambda g: (g[1], -abs(g[0] - start - target)))
            cuts.append(cut)
    cuts.append(w)
    for left, right in pairwise(cuts):
        chunk = strip.crop((left, 0, right, h))
        pad_y = max(24, (int((chunk.width + 48) / 3.2) - h) // 2)
        yield ImageOps.expand(chunk, (24, pad_y), fill=255).convert("RGB")


def load_engine() -> Callable[[Image.Image], str]:
    try:
        from huggingface_hub import snapshot_download
        from manga_ocr import MangaOcr

        snapshot = snapshot_download("kha-white/manga-ocr-base", local_files_only=True)
        return MangaOcr(pretrained_model_name_or_path=snapshot)
    except Exception as exc:
        raise RuntimeError(
            "Local Manga OCR unavailable. Install manga-ocr and cache kha-white/manga-ocr-base "
            f"in the OCR environment, or set ocr.python to its interpreter. {exc}"
        ) from exc


def recognize(paths: list[str]) -> list[dict[str, str]]:
    engine = load_engine()
    results = []
    for path in paths:
        try:
            parts = [engine(chunk).strip() for chunk in prepare_banner(Path(path))]
            if not all(parts):
                raise ValueError("Empty OCR chunk")
            results.append({"text": "".join(parts)})
        except Exception as exc:
            results.append({"error": str(exc) or type(exc).__name__})
    return results


if __name__ == "__main__":
    with redirect_stdout(sys.stderr):
        try:
            response = {"results": recognize(json.load(sys.stdin))}
        except Exception as error:
            response = {"error": str(error)}
    print(json.dumps(response))
