"""Symmetric Name measurements. Only decoded, flattened pixels enter this module."""

from __future__ import annotations

from statistics import median

from PIL import Image, ImageChops, ImageFilter, ImageStat

from quria.modules.name.qc import measure_rgba


def _solid(image: Image.Image) -> Image.Image:
    return image.getchannel("A").point(lambda a: 255 if a >= 220 else 0)


def geometry(image: Image.Image) -> dict:
    if image.height != 128:
        raise ValueError("Expected a 128 px high nameplate")
    r, g, b, a = image.split()
    name = _solid(image).crop((0, 0, image.width, 79)).getbbox()
    minimum = ImageChops.darker(ImageChops.darker(r, g), b)
    white = ImageChops.multiply(minimum.point(lambda x: 255 if x >= 236 else 0),
                                a.point(lambda x: 255 if x >= 235 else 0))
    va = white.crop((0, 79, image.width, 128)).getbbox()
    if name is None or va is None:
        raise ValueError("Missing Name or VA foreground")
    return {"width": name[2] - name[0], "name_top": name[1], "va_top": va[1] + 79}


def pair_metrics(reference: Image.Image, candidate: Image.Image) -> dict:
    images = [im.convert("RGBA") for im in (reference, candidate)]
    qc = measure_rgba(*images)
    iou, mae = qc["alpha_iou_pct"], qc["pixel_mae_pct"]
    a, b = map(geometry, images)
    return {"iou": iou, "mae": mae, "loss": (mae / 100 + 1 - iou / 100) / 2,
            **{key: abs(a[key] - b[key]) for key in a}}


def check_output(image: Image.Image) -> None:
    """Require a safe solid margin and at least one clear row between ink bands."""
    mask = _solid(image)
    box = mask.getbbox()
    if not box or min(box[:2]) <= 0 or box[2] >= image.width or box[3] >= image.height:
        raise ValueError("Empty or clipped foreground")
    if not _separable(mask):
        raise ValueError("No clear separation between lines")
    geometry(image)


def _separable(mask: Image.Image) -> bool:
    return any(not mask.crop((0, y, mask.width, y + 1)).getbbox() for y in range(65, 85))


def _gradient(image: Image.Image, start: int, end: int) -> list | None:
    """Eight normalized height bins of opaque interiors, with dark/light RGB quartiles."""
    band = image.crop((0, start, image.width, end))
    solid = band.getchannel("A").point(lambda a: 255 if a >= 250 else 0)
    box = solid.getbbox()
    if not box or box[3] - box[1] < 8:
        return None
    solid = solid.filter(ImageFilter.MinFilter(3))
    bins = [[] for _ in range(8)]
    for y in range(box[1], box[3]):
        for x in range(box[0], box[2]):
            if solid.getpixel((x, y)):
                bins[8 * (y - box[1]) // (box[3] - box[1])].append(band.getpixel((x, y))[:3])
    result = []
    for samples in bins:
        if len(samples) < 16:
            result.append(None)
            continue
        samples.sort(key=lambda rgb: (sum(rgb), rgb))
        n = len(samples) // 4
        result.append([[median(c) for c in zip(*group)] for group in (samples[:n], samples[-n:])])
    return result


def diagnostics(image: Image.Image) -> dict:
    image = image.convert("RGBA")
    solid = _solid(image)
    if not _separable(solid):
        return {"unavailable": "Ambiguous Name and VA separation"}
    near = solid.filter(ImageFilter.MaxFilter(11))
    shadow = []
    for y in range(79):
        for x in range(image.width):
            r, g, b, a = image.getpixel((x, y))
            if (15 <= a <= 210 and max(r, g, b) < 145 and max(r, g, b) - min(r, g, b) <= 18
                    and near.getpixel((x, y))):
                shadow.append((r, g, b, a))
    alpha = image.getchannel("A").crop((0, 79, image.width, 128))
    return {
        "geometry": geometry(image),
        "name_solid_pixels": solid.crop((0, 0, image.width, 79)).histogram()[255],
        "shadow": {"pixels": len(shadow), "median_rgba": [median(c) for c in zip(*shadow)]}
                  if len(shadow) >= 16 else None,
        "va_alpha_x": [ImageStat.Stat(alpha.crop((x, 0, x + 1, alpha.height))).mean[0]
                       for x in range(alpha.width)],
        "va_alpha_y": [ImageStat.Stat(alpha.crop((0, y, alpha.width, y + 1))).mean[0]
                       for y in range(alpha.height)],
        "name_gradient": _gradient(image, 0, 79),
        "va_gradient": _gradient(image, 79, 128),
    }


def comparison(images: list[Image.Image]) -> Image.Image:
    """Reference, control, candidate, absolute alpha error, red/cyan contour overlay."""
    ref, _, candidate = images
    delta = ImageChops.difference(ref.getchannel("A"), candidate.getchannel("A"))
    edges = []
    for image in (ref, candidate):
        ink = _solid(image)
        edges.append(ImageChops.subtract(ink, ink.filter(ImageFilter.MinFilter(3))))
    overlay = Image.merge("RGB", (edges[0], edges[1], edges[1]))
    strip = Image.new("RGB", (ref.width * 5, ref.height), (53, 61, 73))
    for i, image in enumerate(images):
        strip.paste(image, (i * ref.width, 0), image.getchannel("A"))
    strip.paste(delta, (3 * ref.width, 0))
    strip.paste(overlay, (4 * ref.width, 0))
    return strip
