import argparse
import csv
import json
import pathlib
import re
import sqlite3
import sys
import time
from PIL import Image, ImageDraw, ImageOps
from manga_ocr import MangaOcr

sys.stdout.reconfigure(encoding="utf-8")

MANIFEST_PATH = pathlib.Path(r"_work\quria_serif\reports\manifest.csv")
MISSING_DIR = pathlib.Path(r"_work\quria_serif\reports\Missing_Masters")
OUT_CSV = pathlib.Path(r"_work\quria_serif\serif_master.csv")
SAMPLE_SHEET = pathlib.Path(r"_work\quria_serif\ocr_sample_check.png")
CONFIG_PATH = pathlib.Path("config.json")

CSV_FIELDS = [
    "filename",
    "unit_id",
    "variant",
    "variant_label",
    "character_en",
    "character_jp",
    "jp_text",
    "jp_source",
    "en_text",
    "lore_notes",
    "status",
]

FNAME_RE = re.compile(r"^chara_serif_(\d+)(?:_(\d+))?\.png$", re.IGNORECASE)


def load_jp_names_from_master_db() -> dict[str, str]:
    if not CONFIG_PATH.exists():
        return {}
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    src = cfg.get("sources", {})
    dbv = src.get("master_db") or src.get("master_db_path") or ""
    dbp = (dbv.get("local_path") or dbv.get("path") or "") if isinstance(dbv, dict) else str(dbv)
    if not dbp or not pathlib.Path(dbp).exists():
        return {}
    try:
        con = sqlite3.connect(f"file:{pathlib.Path(dbp).as_posix()}?mode=ro", uri=True)
        rows = con.execute("SELECT unit_id, unit_name FROM unit_data").fetchall()
        con.close()
        return {str(uid): str(name) for uid, name in rows if name}
    except Exception:
        return {}


def resolve_jp_png(row: dict) -> pathlib.Path | None:
    fname = row.get("filename", "")
    candidates = [
        row.get("jp_path"),
        row.get("source_jp_path"),
        row.get("missing_master_path"),
        str(MISSING_DIR / fname),
        str(pathlib.Path(r"D:\CDN\a\unit\serif") / fname),
    ]
    for c in candidates:
        if c:
            p = pathlib.Path(c)
            if p.is_file():
                return p
    return None


def prep_black_on_white(png_path: pathlib.Path, target_h: int = 64) -> Image.Image:
    img = Image.open(png_path).convert("RGBA")
    alpha = img.getchannel("A")
    bbox = alpha.getbbox()
    if bbox is None:
        return Image.new("RGB", (64, 64), (255, 255, 255))
    cropped = alpha.crop(bbox)
    w, h = cropped.size
    if h < target_h:
        scale = target_h / float(h)
        cropped = cropped.resize((max(1, round(w * scale)), target_h), Image.Resampling.LANCZOS)
    return ImageOps.invert(cropped).convert("RGB")


def pad_for_vit(strip: Image.Image, max_aspect: float = 3.2, min_pad: int = 24) -> Image.Image:
    w, h = strip.size
    pad_x = min_pad
    needed_h = max(h + 2 * min_pad, int((w + 2 * pad_x) / max_aspect))
    pad_y = max(min_pad, (needed_h - h) // 2)
    canvas = Image.new("RGB", (w + 2 * pad_x, h + 2 * pad_y), (255, 255, 255))
    canvas.paste(strip, (pad_x, pad_y))
    return canvas


def split_wide_strip(strip: Image.Image, max_ratio: float = 6.0) -> list[Image.Image]:
    w, h = strip.size
    if w / float(h) <= max_ratio:
        return [strip]

    gray = strip.convert("L")
    px = gray.load()
    # A column is a "gap" if its darkest pixel is near white (>= 245)
    is_gap = [all(px[x, y] >= 245 for y in range(h)) for x in range(w)]

    # Group contiguous gap runs: (start, end, length, center)
    gaps = []
    x = 0
    while x < w:
        if is_gap[x]:
            s = x
            while x < w and is_gap[x]:
                x += 1
            gaps.append((s, x, x - s, (s + x) // 2))
        else:
            x += 1

    target_w = int(h * 4.8)
    min_gap_w = max(3, int(h * 0.06))
    cuts = [0]
    cur = 0
    while w - cur > int(h * max_ratio):
        lo = cur + int(target_w * 0.55)
        hi = min(w - h, cur + int(target_w * 1.25))
        cand = [g for g in gaps if lo <= g[3] <= hi and g[2] >= min_gap_w]
        if not cand:
            cand = [g for g in gaps if lo <= g[3] <= hi]
        if not cand:
            break
        # Prefer widest gap; tie-break by proximity to target_w
        best = max(cand, key=lambda g: (g[2], -abs(g[3] - (cur + target_w))))
        cuts.append(best[3])
        cur = best[3]
    cuts.append(w)

    chunks = []
    for a, b in zip(cuts, cuts[1:]):
        if b - a > 4:
            chunks.append(strip.crop((a, 0, b, h)))
    return chunks or [strip]


def ocr_strip(mocr: MangaOcr, strip: Image.Image, mode: str) -> str:
    if mode == "pad":
        return mocr(pad_for_vit(strip)).strip()
    chunks = split_wide_strip(strip)
    return "".join(mocr(pad_for_vit(ch)).strip() for ch in chunks)


def parse_meta(row: dict, jp_names: dict[str, str]) -> dict:
    fname = row.get("filename", "")
    m = FNAME_RE.match(fname)
    unit_id = row.get("unit_id") or (m.group(1) if m else "")
    variant = row.get("variant") or ((m.group(2) if m and m.group(2) else "base") if m else "")
    variant_label = row.get("variant_label") or ("Base" if variant == "base" else f"Variant _{variant}")
    char_en = row.get("character_en") or row.get("character_name") or row.get("character") or ""
    char_jp = row.get("character_jp") or row.get("unit_name_jp") or jp_names.get(str(unit_id), "")
    return {
        "filename": fname,
        "unit_id": str(unit_id),
        "variant": str(variant),
        "variant_label": variant_label,
        "character_en": char_en,
        "character_jp": char_jp,
    }


def run_sample(missing_rows: list[dict], jp_names: dict[str, str], count: int) -> None:
    sized = []
    for r in missing_rows:
        p = resolve_jp_png(r)
        if p:
            with Image.open(p) as im:
                sized.append((im.width, r, p))
    sized.sort(key=lambda t: t[0])
    half = count // 2
    picked = sized[len(sized) // 3 : len(sized) // 3 + half] + sized[-(count - half) :]

    mocr = MangaOcr()
    strips_for_sheet = []
    print(f"=== SAMPLE BENCHMARK ({len(picked)} files: normal + widest) ===")
    for orig_w, r, p in picked:
        strip = prep_black_on_white(p)
        t_pad = ocr_strip(mocr, strip, "pad")
        t_chk = ocr_strip(mocr, strip, "chunk")
        diff_flag = " [DIFF]" if t_pad != t_chk else ""
        meta = parse_meta(r, jp_names)
        print(f"{meta['filename']} (w={orig_w}, char={meta['character_en'] or meta['character_jp']}){diff_flag}")
        print(f"  pad  : {t_pad}")
        print(f"  chunk: {t_chk}")
        strips_for_sheet.append((f"{meta['filename']} (w={orig_w})", strip))

    # Build verification contact sheet
    max_w = max(s.width for _, s in strips_for_sheet) + 40
    row_h = 104
    sheet = Image.new("RGB", (max(max_w, 720), row_h * len(strips_for_sheet) + 20), (245, 245, 245))
    draw = ImageDraw.Draw(sheet)
    for idx, (label, strip) in enumerate(strips_for_sheet):
        y = 10 + idx * row_h
        draw.text((16, y), label, fill=(20, 20, 20))
        sheet.paste(strip, (16, y + 22))
        draw.line([(0, y + row_h - 4), (sheet.width, y + row_h - 4)], fill=(210, 210, 210), width=1)
    sheet.save(SAMPLE_SHEET)
    print(f"\nSaved visual check sheet -> {SAMPLE_SHEET}")


def run_full(
    missing_rows: list[dict],
    held_rows: list[dict],
    jp_names: dict[str, str],
    mode: str,
    resume: bool,
) -> None:
    existing: dict[str, dict] = {}
    if resume and OUT_CSV.exists():
        with OUT_CSV.open("r", encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                existing[r["filename"]] = r
        print(f"Resuming: loaded {len(existing)} existing rows from {OUT_CSV}")

    mocr = MangaOcr()
    results = dict(existing)
    t0 = time.time()
    todo = [r for r in missing_rows if r.get("filename") not in results]

    def flush():
        OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
        ordered = sorted(results.values(), key=lambda x: x["filename"])
        with OUT_CSV.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            w.writeheader()
            w.writerows(ordered)

    # Track the 1 TWO_LINE_NEEDS_RERENDER item too (EN text already exists in Crunchyroll/)
    for hr in held_rows:
        fn = hr.get("filename", "")
        if fn and fn not in results:
            meta = parse_meta(hr, jp_names)
            results[fn] = {
                **meta,
                "jp_text": "",
                "jp_source": "crunchyroll_two_line_en_exists",
                "en_text": "",
                "lore_notes": "TWO_LINE_NEEDS_RERENDER: transcribe existing Crunchyroll EN PNG for 1-line re-render",
                "status": "NEEDS_EN_TRANSCRIBE_RERENDER",
            }

    for i, r in enumerate(todo, 1):
        meta = parse_meta(r, jp_names)
        p = resolve_jp_png(r)
        if not p:
            jp_text, status = "", "PNG_NOT_FOUND"
        else:
            strip = prep_black_on_white(p)
            jp_text = ocr_strip(mocr, strip, mode)
            status = "OCR_DONE_NEEDS_TL"

        results[meta["filename"]] = {
            **meta,
            "jp_text": jp_text,
            "jp_source": f"manga_ocr_{mode}",
            "en_text": "",
            "lore_notes": "",
            "status": status,
        }
        if i % 10 == 0 or i == len(todo):
            flush()
            elapsed = time.time() - t0
            rate = i / max(elapsed, 0.1)
            eta = (len(todo) - i) / max(rate, 0.01)
            print(f"[{i}/{len(todo)}] {meta['filename']} -> {jp_text}  (ETA ~{eta:.0f}s)")

    flush()
    print(f"\nDone! Total rows in {OUT_CSV}: {len(results)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=0, help="Run benchmark on N files (normal + widest)")
    ap.add_argument("--mode", choices=["pad", "chunk"], default="chunk", help="OCR strategy for full run")
    ap.add_argument("--resume", action="store_true", help="Resume existing serif_master.csv")
    args = ap.parse_args()

    rows = list(csv.DictReader(MANIFEST_PATH.open(encoding="utf-8")))
    missing_rows = [r for r in rows if r.get("problem") == "MISSING_EN_ASSET"]
    held_rows = [r for r in rows if r.get("problem") == "TWO_LINE_NEEDS_RERENDER"]
    jp_names = load_jp_names_from_master_db()

    if args.sample > 0:
        run_sample(missing_rows, jp_names, args.sample)
    else:
        run_full(missing_rows, held_rows, jp_names, args.mode, args.resume)


if __name__ == "__main__":
    main()