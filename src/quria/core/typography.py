"""Round 6A 2x-supersampled Pillow typography, gradient, and luminous halo renderer."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import struct
import sys
from typing import Any, Optional, Sequence
import unicodedata
import warnings

from quria.core.database import STYLE_PINK
from quria.core.guards import sha256_file
from quria.core.name_resolver import PAREN_SUFFIX_RE

try:
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

    PIL_AVAILABLE = True
except ImportError:
    Image = None  # type: ignore[assignment]
    ImageChops = None  # type: ignore[assignment]
    ImageDraw = None  # type: ignore[assignment]
    ImageFilter = None  # type: ignore[assignment]
    ImageFont = None  # type: ignore[assignment]
    PIL_AVAILABLE = False


ORNAMENTAL_FALLBACK_SYMBOLS: frozenset[str] = frozenset("★☆♡♥♪♫✦✧♦♣♠")


@dataclass(frozen=True)
class FontSpec:
    """Font file, TTC face index, and optional synthetic stroke thickening."""

    path: Path
    index: int = 0
    synthetic_bold: bool = False

    @property
    def label(self) -> str:
        if self.index:
            return f"{self.path.name}#{self.index}"
        return self.path.name


@dataclass(frozen=True)
class NameRenderProfile:
    """Experimental two-line settings. Distances use native pixels."""

    font: str
    font_sha256: str
    natural_width: float = 0.95
    side_margin: float = 3.0
    name_top: float = 1.5
    stroke: float = 3.5
    shadow_blur: float = 1.3
    shadow_opacity: float = 0.65
    va_top: float = 84.0
    pill_padding: float = 5.0
    pill_opacity: int = 165
    adjust_gradients: bool = False


def resolve_name_profile(
    profile: NameRenderProfile, override: Optional[Path] = None,
) -> tuple[Path, Optional[NameRenderProfile], str]:
    """Bind the experiment to an exact font. An explicit override always wins."""
    path = override if override is not None else Path(profile.font)
    if override is not None and not path.is_file():
        raise FileNotFoundError(f"Font file not found: {path}")
    if path.is_file() and sha256_file(path) == profile.font_sha256:
        return path, profile, "CALIBRATED"
    fallback = resolve_draft_font(override)
    if fallback is None:
        raise FileNotFoundError("No portable Bold font for Round 6A fallback")
    return fallback, None, "OVERRIDE_ROUND6A" if override else "FALLBACK_ROUND6A"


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


@lru_cache(maxsize=64)
def _load_font_cmap_codepoints(font_path: Path, face_index: int = 0) -> frozenset[int]:
    """Read supported Unicode codepoints directly from SFNT/TTC `cmap` without fontTools."""
    try:
        data = font_path.read_bytes()
    except OSError:
        return frozenset()
    if len(data) < 12:
        return frozenset()
    try:
        offset = 0
        if data[:4] == b"ttcf":
            num_fonts = struct.unpack_from(">I", data, 8)[0]
            if face_index < 0 or face_index >= num_fonts:
                return frozenset()
            offset = struct.unpack_from(">I", data, 12 + 4 * face_index)[0]
        num_tables = struct.unpack_from(">H", data, offset + 4)[0]
        cmap_off: Optional[int] = None
        for idx in range(num_tables):
            t_off = offset + 12 + 16 * idx
            if t_off + 16 > len(data):
                break
            if data[t_off : t_off + 4] == b"cmap":
                cmap_off = struct.unpack_from(">I", data, t_off + 8)[0]
                break
        if cmap_off is None or cmap_off + 4 > len(data):
            return frozenset()

        num_sub = struct.unpack_from(">H", data, cmap_off + 2)[0]
        priority = {(3, 10): 0, (0, 4): 1, (0, 3): 2, (3, 1): 3}
        subtables: list[tuple[int, int]] = []
        for idx in range(num_sub):
            rec_off = cmap_off + 4 + 8 * idx
            if rec_off + 8 > len(data):
                break
            p_id, e_id, s_off = struct.unpack_from(">HHI", data, rec_off)
            if (p_id, e_id) in priority:
                subtables.append((priority[(p_id, e_id)], cmap_off + s_off))
        subtables.sort(key=lambda item: item[0])

        for _, sub_off in subtables:
            if sub_off + 2 > len(data):
                continue
            fmt = struct.unpack_from(">H", data, sub_off)[0]
            if fmt == 12 and sub_off + 16 <= len(data):
                n_groups = struct.unpack_from(">I", data, sub_off + 12)[0]
                cps: set[int] = set()
                for grp in range(n_groups):
                    g_off = sub_off + 16 + 12 * grp
                    if g_off + 12 > len(data):
                        break
                    start, end, start_gid = struct.unpack_from(">III", data, g_off)
                    if end < start or start > 0x10FFFF:
                        continue
                    clamped_end = min(end, 0x10FFFF)
                    first_cp = start + 1 if start_gid == 0 else start
                    if first_cp <= clamped_end:
                        cps.update(range(first_cp, clamped_end + 1))
                return frozenset(cps)
            if fmt == 4 and sub_off + 14 <= len(data):
                seg_x2 = struct.unpack_from(">H", data, sub_off + 6)[0]
                seg_count = seg_x2 // 2
                end_codes = sub_off + 14
                start_codes = end_codes + seg_x2 + 2
                id_deltas = start_codes + seg_x2
                id_ranges = id_deltas + seg_x2
                if id_ranges + seg_x2 > len(data):
                    continue
                cps = set()
                for seg in range(seg_count):
                    ec = struct.unpack_from(">H", data, end_codes + 2 * seg)[0]
                    sc = struct.unpack_from(">H", data, start_codes + 2 * seg)[0]
                    delta = struct.unpack_from(">h", data, id_deltas + 2 * seg)[0]
                    ro = struct.unpack_from(">H", data, id_ranges + 2 * seg)[0]
                    if sc == 0xFFFF and ec == 0xFFFF:
                        continue
                    if ro == 0:
                        for cp in range(sc, ec + 1):
                            if ((cp + delta) & 0xFFFF) != 0:
                                cps.add(cp)
                    else:
                        for cp in range(sc, ec + 1):
                            addr = id_ranges + 2 * seg + ro + 2 * (cp - sc)
                            if addr + 2 > len(data):
                                break
                            gid = struct.unpack_from(">H", data, addr)[0]
                            if gid != 0 and ((gid + delta) & 0xFFFF) != 0:
                                cps.add(cp)
                return frozenset(cps)
    except (struct.error, ValueError):
        return frozenset()
    return frozenset()


def _pil_probe_has_glyph(font_spec: FontSpec, char: str) -> bool:
    """Fallback glyph probe using Pillow `.notdef` comparison when SFNT cmap is unavailable."""
    if not PIL_AVAILABLE:
        return False
    try:
        pil_font = ImageFont.truetype(str(font_spec.path), 40, index=font_spec.index)
        bbox = pil_font.getbbox(char)
        if bbox is None:
            return False
        mask_char = bytes(pil_font.getmask(char))
        mask_todef = bytes(pil_font.getmask("\u0378"))
        return bool(mask_char) and mask_char != mask_todef
    except OSError:
        return False


def font_has_glyph(font_spec: FontSpec, char: str) -> bool:
    """Return True if `font_spec` contains a non-.notdef glyph for `char`."""
    if not char or char.isspace():
        return True
    cps = _load_font_cmap_codepoints(font_spec.path.resolve(), font_spec.index)
    if cps:
        return ord(char) in cps
    return _pil_probe_has_glyph(font_spec, char)


def resolve_symbol_fallback_fonts(primary_font: Optional[Path] = None) -> list[FontSpec]:
    """Return ordered monochrome outline fallback fonts (excluding color emoji fonts)."""
    primary_resolved = primary_font.resolve() if primary_font is not None else None
    candidates: list[tuple[Path, int, bool]] = []
    if sys.platform.startswith("win"):
        win_fonts = Path("C:/Windows/Fonts")
        candidates.extend([
            (win_fonts / "meiryob.ttc", 0, False),
            (win_fonts / "YuGothB.ttc", 0, False),
            (win_fonts / "seguisym.ttf", 0, True),
            (win_fonts / "arialbd.ttf", 0, False),
            (win_fonts / "ARIALBD.TTF", 0, False),
            (win_fonts / "msgothic.ttc", 0, False),
        ])
    elif sys.platform == "darwin":
        candidates.extend([
            (Path("/System/Library/Fonts/Hiragino Sans GB.ttc"), 0, False),
            (Path("/Library/Fonts/Arial Unicode.ttf"), 0, False),
            (Path("/System/Library/Fonts/Supplemental/Apple Symbols.ttf"), 0, True),
        ])
    candidates.extend([
        (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"), 0, False),
        (Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"), 0, False),
        (Path("/usr/share/fonts/truetype/noto/NotoSansSymbols-Bold.ttf"), 0, False),
        (Path("/usr/share/fonts/truetype/noto/NotoSansSymbols2-Regular.ttf"), 0, True),
        (Path("/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"), 0, False),
        (Path("/usr/share/fonts/truetype/freefont/FreeSerifBold.ttf"), 0, False),
        (Path("/usr/share/fonts/truetype/ancient-scripts/Symbola.ttf"), 0, True),
    ])

    resolved: list[FontSpec] = []
    seen: set[tuple[Path, int]] = set()
    for path, index, syn_bold in candidates:
        if not path.is_file():
            continue
        norm = path.resolve()
        if primary_resolved is not None and norm == primary_resolved and index == 0:
            continue
        if (norm, index) not in seen:
            seen.add((norm, index))
            resolved.append(FontSpec(norm, index=index, synthetic_bold=syn_bold))

    linux_fonts = Path("/usr/share/fonts")
    if linux_fonts.is_dir():
        for name, syn_bold in (
            ("DejaVuSans-Bold.ttf", False),
            ("DejaVuSerif-Bold.ttf", False),
            ("NotoSansSymbols-Bold.ttf", False),
            ("NotoSansSymbols2-Regular.ttf", True),
            ("FreeSansBold.ttf", False),
            ("Symbola.ttf", True),
        ):
            for found in sorted(linux_fonts.rglob(name)):
                if not found.is_file():
                    continue
                norm = found.resolve()
                if primary_resolved is not None and norm == primary_resolved:
                    continue
                if (norm, 0) not in seen:
                    seen.add((norm, 0))
                    resolved.append(FontSpec(norm, index=0, synthetic_bold=syn_bold))
                    break

    return resolved


def _is_visible_glyph_char(char: str) -> bool:
    if not char or char.isspace():
        return False
    return unicodedata.category(char) != "Cc"


def find_missing_glyphs(
    text: str,
    primary_font: Path,
    fallback_fonts: Optional[Sequence[FontSpec]] = None,
) -> list[str]:
    """Return ordered unique printable characters lacking coverage in primary + fallbacks."""
    primary_spec = FontSpec(primary_font)
    chain = (
        resolve_symbol_fallback_fonts(primary_font)
        if fallback_fonts is None
        else list(fallback_fonts)
    )
    missing: list[str] = []
    seen: set[str] = set()
    for ch in text or "":
        if not _is_visible_glyph_char(ch) or ch in seen:
            continue
        if font_has_glyph(primary_spec, ch) or any(font_has_glyph(fb, ch) for fb in chain):
            continue
        seen.add(ch)
        missing.append(ch)
    return missing


def _solve_fallback_font_size(
    probe_draw: Any,
    spec: FontSpec,
    target_cap_h: float,
    default_size: int,
) -> int:
    try:
        probe = ImageFont.truetype(str(spec.path), 100, index=spec.index)
        b_cap = probe_draw.textbbox((0, 0), "H", font=probe, stroke_width=0, anchor="ls")
        cap_h = b_cap[3] - b_cap[1]
        if cap_h >= 25:
            return max(8, int(round(target_cap_h / (cap_h / 100.0))))
    except OSError:
        pass
    return default_size


def render_text_mask_with_fallback(
    text: str,
    primary_font: Path,
    size_2x: int,
    *,
    fallback_fonts: Optional[Sequence[FontSpec]] = None,
) -> tuple[Any, list[str], list[str], list[str]]:
    """Render a monochrome 2x text mask with per-glyph monochrome fallback and optical centering.

    Contract:
    - `fallback_fonts is None`: auto-resolves OS monochrome symbol fallback chain.
    - `fallback_fonts == ()`: disables fallback explicitly so missing glyphs are reported cleanly.
    """
    if not PIL_AVAILABLE:
        raise RuntimeError("Pillow is required for glyph rendering.")
    primary_spec = FontSpec(primary_font)
    chain = (
        resolve_symbol_fallback_fonts(primary_font)
        if fallback_fonts is None
        else list(fallback_fonts)
    )

    # Segment text into runs of (kind, text_or_char, FontSpec), keeping primary fast-path intact.
    items: list[tuple[str, str, FontSpec]] = []
    fallback_fonts_used: list[str] = []
    fallback_glyphs_used: list[str] = []
    missing_glyphs: list[str] = []
    seen_fb_fonts: set[str] = set()
    seen_fb_glyphs: set[str] = set()
    seen_missing: set[str] = set()

    for ch in text or "":
        if not _is_visible_glyph_char(ch):
            if items and items[-1][0] == "text":
                kind, prev_txt, prev_spec = items[-1]
                items[-1] = (kind, prev_txt + ch, prev_spec)
            else:
                items.append(("text", ch, primary_spec))
            continue

        if font_has_glyph(primary_spec, ch):
            chosen = primary_spec
            is_fb = False
        else:
            chosen_fb = next((fb for fb in chain if font_has_glyph(fb, ch)), None)
            if chosen_fb is not None:
                chosen = chosen_fb
                is_fb = True
                if chosen.label not in seen_fb_fonts:
                    seen_fb_fonts.add(chosen.label)
                    fallback_fonts_used.append(chosen.label)
                if ch not in seen_fb_glyphs:
                    seen_fb_glyphs.add(ch)
                    fallback_glyphs_used.append(ch)
            else:
                chosen = primary_spec
                is_fb = False
                if ch not in seen_missing:
                    seen_missing.add(ch)
                    missing_glyphs.append(ch)

        if is_fb and ch in ORNAMENTAL_FALLBACK_SYMBOLS:
            items.append(("ornamental", ch, chosen))
        elif items and items[-1][0] == "text" and items[-1][2] == chosen:
            kind, prev_txt, prev_spec = items[-1]
            items[-1] = (kind, prev_txt + ch, prev_spec)
        else:
            items.append(("text", ch, chosen))

    # Single-run primary fast path: bit-exact compatibility with legacy single-call rendering.
    if not fallback_glyphs_used:
        font = ImageFont.truetype(str(primary_font), size_2x)
        left, top, right, bottom = font.getbbox(text) or (0, 0, 0, 0)
        mask = Image.new("L", (max(1, right - left + 16), max(1, bottom - top + 16)), 0)
        ImageDraw.Draw(mask).text((8 - left, 8 - top), text, font=font, fill=255)
        return mask, fallback_fonts_used, fallback_glyphs_used, missing_glyphs

    probe_img = Image.new("L", (4, 4), 0)
    probe_draw = ImageDraw.Draw(probe_img)
    pil_primary = ImageFont.truetype(str(primary_font), size_2x)
    b_cap = probe_draw.textbbox((0, 0), "H", font=pil_primary, stroke_width=0, anchor="ls")
    primary_cap_h = max(8, b_cap[3] - b_cap[1])
    ornamental_target_h = max(4, round(primary_cap_h * 0.80))
    ornamental_pad = max(2, round(size_2x * 0.04))

    font_cache: dict[tuple[FontSpec, int], Any] = {(primary_spec, size_2x): pil_primary}

    def _get_pil(spec: FontSpec, sz: int) -> Any:
        key = (spec, sz)
        if key not in font_cache:
            font_cache[key] = ImageFont.truetype(str(spec.path), sz, index=spec.index)
        return font_cache[key]

    positioned: list[dict[str, Any]] = []
    cursor_x = 0.0
    min_x = 0.0
    max_x = 0.0
    min_y = 0.0
    max_y = 0.0
    has_bounds = False

    def _expand_bounds(x0: float, y0: float, x1: float, y1: float) -> None:
        nonlocal min_x, max_x, min_y, max_y, has_bounds
        if not has_bounds:
            min_x, min_y, max_x, max_y = x0, y0, x1, y1
            has_bounds = True
        else:
            min_x = min(min_x, x0)
            min_y = min(min_y, y0)
            max_x = max(max_x, x1)
            max_y = max(max_y, y1)

    for idx, (kind, content, spec) in enumerate(items):
        if kind == "text":
            if spec == primary_spec:
                sz = size_2x
                stroke_w = 0
            else:
                sz = _solve_fallback_font_size(probe_draw, spec, primary_cap_h, size_2x)
                stroke_w = max(1, round(sz * 0.025)) if spec.synthetic_bold else 0
            pil_f = _get_pil(spec, sz)
            adv = float(probe_draw.textlength(content, font=pil_f))
            bbox = probe_draw.textbbox((0, 0), content, font=pil_f, stroke_width=stroke_w, anchor="ls")
            if bbox[2] > bbox[0] and bbox[3] > bbox[1]:
                _expand_bounds(cursor_x + bbox[0], bbox[1], cursor_x + bbox[2], bbox[3])
            positioned.append({
                "kind": "text",
                "text": content,
                "pil_font": pil_f,
                "stroke_w": stroke_w,
                "x": cursor_x,
            })
            cursor_x += adv
            continue

        # Ornamental symbol: tight ink crop + proportional scale to ~0.80 * primary_cap_h + center at mid cap-height.
        render_sz = max(24, size_2x * 2)
        pil_f = _get_pil(spec, render_sz)
        stroke_w = max(1, round(render_sz * 0.025)) if spec.synthetic_bold else 0
        raw_box = probe_draw.textbbox((0, 0), content, font=pil_f, stroke_width=stroke_w, anchor="ls")
        tmp_w = max(8, raw_box[2] - raw_box[0] + 16)
        tmp_h = max(8, raw_box[3] - raw_box[1] + 16)
        tmp = Image.new("L", (tmp_w, tmp_h), 0)
        ImageDraw.Draw(tmp).text(
            (8 - raw_box[0], 8 - raw_box[1]),
            content,
            font=pil_f,
            fill=255,
            stroke_width=stroke_w,
            stroke_fill=255 if stroke_w else None,
            anchor="ls",
        )
        crop_box = tmp.getbbox()
        if crop_box is None:
            continue
        cropped = tmp.crop(crop_box)
        scale_factor = ornamental_target_h / max(1, cropped.height)
        target_w = max(1, round(cropped.width * scale_factor))
        glyph_img = cropped.resize((target_w, ornamental_target_h), Image.Resampling.LANCZOS)

        prev_ends_space = idx > 0 and items[idx - 1][1][-1:].isspace()
        next_starts_space = idx + 1 < len(items) and items[idx + 1][1][:1].isspace()
        pad_left = 0 if prev_ends_space else ornamental_pad
        pad_right = 0 if next_starts_space else ornamental_pad

        gx = cursor_x + pad_left
        gy = (-primary_cap_h * 0.50) - (glyph_img.height / 2.0)
        _expand_bounds(gx, gy, gx + glyph_img.width, gy + glyph_img.height)
        positioned.append({
            "kind": "glyph",
            "image": glyph_img,
            "x": gx,
            "y": gy,
        })
        cursor_x = gx + glyph_img.width + pad_right

    if not has_bounds:
        return Image.new("L", (16, 16), 0), fallback_fonts_used, fallback_glyphs_used, missing_glyphs

    canvas_w = max(1, int(round(max_x - min_x)) + 16)
    canvas_h = max(1, int(round(max_y - min_y)) + 16)
    origin_x = 8.0 - min_x
    baseline_y = 8.0 - min_y
    mask = Image.new("L", (canvas_w, canvas_h), 0)
    draw = ImageDraw.Draw(mask)

    for entry in positioned:
        if entry["kind"] == "text":
            stroke_w = entry["stroke_w"]
            draw.text(
                (origin_x + entry["x"], baseline_y),
                entry["text"],
                font=entry["pil_font"],
                fill=255,
                stroke_width=stroke_w,
                stroke_fill=255 if stroke_w else None,
                anchor="ls",
            )
        else:
            glyph_img = entry["image"]
            px = int(round(origin_x + entry["x"]))
            py = int(round(baseline_y + entry["y"]))
            cx0 = max(0, px)
            cy0 = max(0, py)
            cx1 = min(canvas_w, px + glyph_img.width)
            cy1 = min(canvas_h, py + glyph_img.height)
            if cx1 > cx0 and cy1 > cy0:
                glyph_crop = glyph_img.crop((cx0 - px, cy0 - py, cx1 - px, cy1 - py))
                region = mask.crop((cx0, cy0, cx1, cy1))
                # Mutate mask in place so `draw` stays bound to the returned Image across runs.
                mask.paste(ImageChops.lighter(region, glyph_crop), (cx0, cy0))

    return mask, fallback_fonts_used, fallback_glyphs_used, missing_glyphs


def draw_ui_text_with_fallback(
    image: Any,
    draw: Any,
    xy: tuple[int, int],
    text: str,
    font: Any,
    fill: tuple[int, int, int] | tuple[int, int, int, int],
    *,
    max_width: Optional[int] = None,
    fallback_fonts: Optional[Sequence[FontSpec]] = None,
) -> None:
    """Draw contact-sheet/UI text using per-glyph symbol fallback only when needed."""
    if not text:
        return
    font_path_str = getattr(font, "path", None)
    font_size = getattr(font, "size", None)
    if not font_path_str or not font_size:
        draw.text(xy, text, font=font, fill=fill)
        return
    font_path = Path(font_path_str)
    if not font_path.is_file() or not find_missing_glyphs(text, font_path, fallback_fonts=()):
        draw.text(xy, text, font=font, fill=fill)
        return

    mask, _, _, _ = render_text_mask_with_fallback(
        text,
        font_path,
        max(8, int(font_size)) * 2,
        fallback_fonts=fallback_fonts,
    )
    mask = mask.resize(((mask.width + 1) // 2, (mask.height + 1) // 2), Image.Resampling.LANCZOS)
    bbox = mask.getbbox()
    if bbox is None:
        return
    ink = mask.crop(bbox)
    if max_width is not None and max_width > 0 and ink.width > max_width:
        ink = ink.crop((0, 0, max_width, ink.height))

    ref_box = draw.textbbox((0, 0), "Hg", font=font)
    ref_mid = (ref_box[1] + ref_box[3]) / 2.0
    px = int(xy[0])
    py = int(round(xy[1] + ref_mid - (ink.height / 2.0)))
    if py < 0:
        if -py >= ink.height:
            return
        ink = ink.crop((0, -py, ink.width, ink.height))
        py = 0
    if px < 0:
        if -px >= ink.width:
            return
        ink = ink.crop((-px, 0, ink.width, ink.height))
        px = 0
    if px >= image.width or py >= image.height:
        return
    if px + ink.width > image.width or py + ink.height > image.height:
        ink = ink.crop((0, 0, min(ink.width, image.width - px), min(ink.height, image.height - py)))
    if ink.width <= 0 or ink.height <= 0:
        return
    paste_fill = fill[:3] if image.mode == "RGB" else fill
    image.paste(paste_fill, (px, py, px + ink.width, py + ink.height), ink)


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
    shadow_rgb: tuple[int, int, int] = (36, 36, 40),
    gradient_bottom: Optional[float] = None,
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
        shadow_layer = Image.new("RGBA", (width, height), (*shadow_rgb, 0))
        shadow_layer.putalpha(shadow_mask)
        layer.alpha_composite(shadow_layer)

    stroke_rgb = _make_vertical_gradient_rgb(width, height, y_top, gradient_bottom or y_bottom, stroke_stops)
    stroke_layer = stroke_rgb.convert("RGBA")
    stroke_layer.putalpha(mask_outer)
    layer.alpha_composite(stroke_layer)

    inner_bbox = mask_inner.getbbox()
    if inner_bbox is not None:
        if fill_stops is not None:
            fill_rgb = _make_vertical_gradient_rgb(
                width, height, float(inner_bbox[1]), gradient_bottom or float(inner_bbox[3]), fill_stops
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
    stroke_override: Optional[int] = None,
) -> dict[str, Any]:
    """Measure Line 1 anchored on baseline ('ls'), with baseline-aligned inline collab tag."""
    font_main = ImageFont.truetype(str(font_path), size1)
    b_cap = draw.textbbox((0, 0), "H", font=font_main, stroke_width=0, anchor="ls")
    cap_h = b_cap[3] - b_cap[1]
    stroke_main = stroke_override or max(5, int(round(cap_h * 0.090)))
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


def _experimental_name(
    canvas: Any, main: str, tag: str, va: str, font: Path, profile: NameRenderProfile,
    fill: list, outline: list, va_outline: list, pink: bool,
) -> Any:
    """Fit visible ink before adding effects. All mask coordinates are at 2x."""
    w, h = canvas.size
    if h != 256 or w not in (512, 1024):
        raise ValueError("Name calibration requires 256x128 or 512x128")
    if find_missing_glyphs(main + tag, font, ()):
        raise ValueError("Missing Name glyph")
    probe = ImageDraw.Draw(canvas)
    stroke = round(2 * profile.stroke)
    size = _solve_font_size_for_cap_height(probe, font, 104, min_size=28)
    max_width = w - round(4 * profile.side_margin)
    while True:
        m = _measure_line1(probe, main, tag, font, size, stroke)
        if m["total_w"] * 0.74 <= max_width or size <= 26:
            break
        size -= 2

    outer = Image.new("L", (int(m["total_w"]) + 48, h))
    inner = Image.new("L", outer.size)
    baseline = 16 - m["top_rel"]
    for mask, edge in ((outer, True), (inner, False)):
        draw = ImageDraw.Draw(mask)
        draw.text((24 - m["b_main"][0], baseline), main, font=m["font_main"],
                  anchor="ls", fill=255, stroke_width=stroke if edge else 0)
        if tag:
            x = 24 + m["w_main"] + m["inline_gap"] - m["b_tag"][0]
            draw.text((x, baseline + m["tag_dy"]), tag, font=m["font_tag"],
                      anchor="ls", fill=255, stroke_width=m["stroke_tag"] if edge else 0)

    def place(mask: Any, box: tuple, width: int, y: int) -> Any:
        ink = mask.crop(box)
        if ink.width != width:
            ink = ink.resize((width, ink.height), Image.Resampling.LANCZOS)
        if y < 2 or y + ink.height > h - 2 or width > w - 4:
            raise ValueError("Clipped line")
        result = Image.new("L", (w, h))
        result.paste(ink, ((w - width) // 2, y))
        return result

    box = outer.getbbox()
    if not box or box[3] == h:
        raise ValueError("Invalid Name mask")
    width = min(max_width, round((box[2] - box[0]) * profile.natural_width))
    top = round(2 * profile.name_top)
    outer, inner = (place(mask, box, width, top) for mask in (outer, inner))
    cap_bottom = top + baseline - box[1]

    va_size = _solve_font_size_for_cap_height(probe, font, 40, min_size=18)
    # Keep the real text, including macrons and the Japanese middle dots in M・A・O.
    va_mask, _, _, missing = render_text_mask_with_fallback(va, font, va_size)
    va_box = va_mask.getbbox()
    if missing or not va_box:
        raise ValueError(f"Missing VA glyphs or empty VA: {missing}")
    va_edge = 6
    va_y = max(round(2 * profile.va_top), outer.getbbox()[3] + va_edge + 8)
    va_width = min(w - 28, va_box[2] - va_box[0])
    if va_y + va_box[3] - va_box[1] + va_edge > h - 4:
        raise ValueError("VA would clip or collide with Name")
    white = place(va_mask, va_box, va_width, va_y)
    # Disk dilation keeps rounded joins across primary and fallback glyphs.
    spans = [white]
    for _ in range(va_edge):
        prev = spans[-1]
        spans.append(ImageChops.lighter(prev, ImageChops.lighter(
            ImageChops.offset(prev, -1, 0), ImageChops.offset(prev, 1, 0))))
    border = spans[-1]
    for dy in range(-va_edge, va_edge + 1):
        dx = round((va_edge ** 2 - dy ** 2) ** 0.5)
        border = ImageChops.lighter(border, ImageChops.offset(spans[dx], 0, dy))
    left, upper, right, lower = border.getbbox()
    padding = round(2 * profile.pill_padding)
    pill = Image.new("L", (w, h))
    ImageDraw.Draw(pill).rounded_rectangle(
        (left - padding, upper - padding, right + padding - 1, lower + padding - 1),
        radius=(lower - upper) // 2 + padding, fill=profile.pill_opacity,
    )
    halo = Image.new("RGBA", (w, h), "white")
    halo.putalpha(_apply_edge_feather(pill.filter(ImageFilter.GaussianBlur(10)), 4, 10))
    canvas.alpha_composite(halo)

    if profile.adjust_gradients:
        # Earlier midtone transition and darker lower outline, anchored above descenders.
        if pink:
            fill = [(0, (255, 255, 255)), (.50, (255, 214, 233)), (1, (252, 170, 205))]
            outline = [(0, (238, 96, 154)), (.48, (228, 105, 155)), (1, (200, 95, 145))]
            va_outline = [(0, (237, 106, 157)), (.48, (204, 85, 136)), (1, (187, 68, 119))]
        else:
            fill = [(0, (255, 255, 255)), (.48, (252, 225, 147)), (1, (248, 186, 99))]
            outline = [(0, (204, 136, 34)), (.45, (184, 129, 23)), (1, (108, 75, 24))]
            va_outline = [(0, (204, 136, 34)), (.40, (153, 102, 34)), (1, (116, 81, 31))]
    canvas.alpha_composite(_render_mask_styled_line(
        (w, h), outer, inner, fill, None, outline, (0, 3), profile.shadow_blur * 2,
        shadow_opacity=profile.shadow_opacity, shadow_rgb=(89, 89, 89),
        gradient_bottom=cap_bottom if profile.adjust_gradients else None,
    ))
    canvas.alpha_composite(_render_mask_styled_line(
        (w, h), border, white, None, (255, 255, 255), va_outline, (0, 0), 0,
        shadow_opacity=0, gradient_bottom=va_y + 40 if profile.adjust_gradients else None,
    ))
    return canvas.resize((w // 2, h // 2), Image.Resampling.LANCZOS)


def render_draft_png(
    text: str,
    width: int,
    height: int,
    style: str,
    font_path: Path,
    dst_path: Path,
    va_text: str = "",
    *,
    profile: Optional[NameRenderProfile] = None,
) -> None:
    """Render a 2x-supersampled Crunchyroll-style two-line (Name + VA:) draft PNG."""
    if not PIL_AVAILABLE:
        raise RuntimeError("Pillow is required for draft rendering. Install with: pip install Pillow")
    if profile is not None:
        override = None if font_path == Path(profile.font) else font_path
        font_path, profile, mode = resolve_name_profile(profile, override)
        if profile is None:
            warnings.warn(f"{mode}: rendering Name with {font_path}", RuntimeWarning, stacklevel=2)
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

    if profile is not None and line2:
        result = _experimental_name(
            canvas, main_part, tag_part, line2, font_path, profile, fill_stops,
            stroke_l1_stops, stroke_l2_stops, style == STYLE_PINK,
        )
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        result.save(dst_path, format="PNG")
        return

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
