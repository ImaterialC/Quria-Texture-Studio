import csv
import pathlib
import re
import sys
from PIL import Image, ImageDraw, ImageOps

sys.stdout.reconfigure(encoding="utf-8")

CSV_PATH = pathlib.Path(r"_work\quria_serif\serif_master.csv")
MANIFEST_PATH = pathlib.Path(r"_work\quria_serif\reports\manifest.csv")
MISSING_DIR = pathlib.Path(r"_work\quria_serif\reports\Missing_Masters")
OUT_DIR = pathlib.Path(r"_work\quria_serif")

SUSPECT_PATTERNS = [
    ("colon_or_weird_punct", re.compile(r"[:：;；/\\|=_~^<>@#$%&*\[\]{}【】]")),
    ("ascii_alnum", re.compile(r"[A-Za-z0-9]")),
    ("ichi_as_dash", re.compile(r"[ァ-ヶー]一|一一|[ぁ-んァ-ヶ！!？?、。]一[ぁ-んァ-ヶ]")),
    ("broken_dots", re.compile(r"(?<!．)．(?!．)|(?<!．)．．(?!．)|\.")),
    ("katakana_after_single_hira", re.compile(r"(?:^|[、。！？\s])[ぁ-ん][ァ-ヶー]{2,}")),
]


def prep_black_on_white(png_path: pathlib.Path, target_h: int = 56) -> Image.Image:
    img = Image.open(png_path).convert("RGBA")
    alpha = img.getchannel("A")
    bbox = alpha.getbbox()
    if bbox is None:
        return Image.new("RGB", (64, target_h), (255, 255, 255))
    cropped = alpha.crop(bbox)
    w, h = cropped.size
    if h < target_h:
        scale = target_h / float(h)
        cropped = cropped.resize((max(1, round(w * scale)), target_h), Image.Resampling.LANCZOS)
    return ImageOps.invert(cropped).convert("RGB")


def find_jp_png(fname: str, manifest_map: dict[str, dict]) -> pathlib.Path | None:
    m = manifest_map.get(fname, {})
    for c in [
        m.get("jp_path"),
        m.get("source_jp_path"),
        m.get("missing_master_path"),
        str(MISSING_DIR / fname),
        str(pathlib.Path(r"D:\CDN\a\unit\serif") / fname),
    ]:
        if c:
            p = pathlib.Path(c)
            if p.is_file():
                return p
    return None


def main() -> None:
    rows = list(csv.DictReader(CSV_PATH.open("r", encoding="utf-8-sig", newline="")))
    manifest_rows = list(csv.DictReader(MANIFEST_PATH.open("r", encoding="utf-8", newline="")))
    manifest_map = {r.get("filename", ""): r for r in manifest_rows}

    total = len(rows)
    empty_jp = [r for r in rows if r.get("status") != "NEEDS_EN_TRANSCRIBE_RERENDER" and not r.get("jp_text", "").strip()]
    empty_char_en = [r for r in rows if not r.get("character_en", "").strip()]
    empty_char_jp = [r for r in rows if not r.get("character_jp", "").strip()]

    print(f"Total rows      : {total}")
    print(f"Empty jp_text   : {len(empty_jp)}")
    print(f"Empty char_en   : {len(empty_char_en)}")
    print(f"Empty char_jp   : {len(empty_char_jp)}")

    held = [r for r in rows if r.get("status") == "NEEDS_EN_TRANSCRIBE_RERENDER"]
    for hr in held:
        fn = hr.get("filename", "")
        m = manifest_map.get(fn, {})
        en_candidates = [
            m.get("en_path"),
            m.get("source_en_path"),
            str(pathlib.Path(r"C:\[Gacha]\PriconneRe-TL\src\BepInEx\Translation\en\Other\Alpha\Serif\Crunchyroll") / fn),
        ]
        found = next((pathlib.Path(c) for c in en_candidates if c and pathlib.Path(c).is_file()), None)
        if found:
            im = prep_black_on_white(found, target_h=96)
            out = OUT_DIR / f"check_{found.stem}.png"
            im.save(out)
            print(f"Saved held EN check PNG -> {out}")
        else:
            print(f"WARNING: Could not find EN PNG for {fn}")

    suspects = []
    for r in rows:
        if r.get("status") == "NEEDS_EN_TRANSCRIBE_RERENDER":
            continue
        txt = r.get("jp_text", "").strip()
        reasons = []
        if len(txt) < 4:
            reasons.append("too_short")
        for tag, pat in SUSPECT_PATTERNS:
            if pat.search(txt):
                reasons.append(tag)
        if reasons:
            suspects.append((r, reasons))

    print(f"\nSuspect JP OCR rows: {len(suspects)}")
    for r, reasons in suspects[:25]:
        print(f"  {r.get('filename')} [{','.join(reasons)}] -> {r.get('jp_text')}")
    if len(suspects) > 25:
        print(f"  ... (+{len(suspects) - 25} more)")

    per_sheet = 25
    for idx in range(0, len(suspects), per_sheet):
        batch = suspects[idx : idx + per_sheet]
        items = []
        for r, reasons in batch:
            p = find_jp_png(r.get("filename", ""), manifest_map)
            if p:
                items.append((f"{r.get('filename')} [{','.join(reasons)}]", prep_black_on_white(p, target_h=52)))
        if not items:
            continue
        max_w = max(s.width for _, s in items) + 40
        row_h = 84
        sheet = Image.new("RGB", (max(max_w, 800), row_h * len(items) + 16), (245, 245, 245))
        draw = ImageDraw.Draw(sheet)
        for i, (label, strip) in enumerate(items):
            y = 8 + i * row_h
            draw.text((14, y), label, fill=(20, 20, 20))
            sheet.paste(strip, (14, y + 18))
            draw.line([(0, y + row_h - 3), (sheet.width, y + row_h - 3)], fill=(210, 210, 210), width=1)
        sheet_path = OUT_DIR / f"ocr_suspect_sheet_{idx // per_sheet + 1}.png"
        sheet.save(sheet_path)
        print(f"Saved suspect sheet -> {sheet_path}")


if __name__ == "__main__":
    main()
