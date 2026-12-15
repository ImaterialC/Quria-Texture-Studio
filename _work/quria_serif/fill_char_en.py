import csv
import pathlib
import sys

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(pathlib.Path("src").resolve()))

CSV_PATH = pathlib.Path(r"_work\quria_serif\serif_master.csv")
MANIFEST_PATH = pathlib.Path(r"_work\quria_serif\reports\manifest.csv")

manifest_rows = list(csv.DictReader(MANIFEST_PATH.open("r", encoding="utf-8", newline="")))
print("manifest.csv columns:", list(manifest_rows[0].keys()) if manifest_rows else [])
if manifest_rows:
    sample = next((r for r in manifest_rows if r.get("problem") == "MISSING_EN_ASSET"), manifest_rows[0])
    print("sample row:", {k: v for k, v in sample.items() if k in ("filename", "unit_id", "character", "character_en", "character_name", "en_name", "unit_name", "unit_name_en", "folder", "character_folder", "target_folder", "display_name")})

manifest_map = {r.get("filename", ""): r for r in manifest_rows}
rows = list(csv.DictReader(CSV_PATH.open("r", encoding="utf-8-sig", newline="")))
fieldnames = list(rows[0].keys())

# Try extracting EN character name from manifest columns first
CANDIDATE_KEYS = [
    "character_en", "unit_name_en", "en_name", "character_name",
    "character_folder", "target_folder", "folder_name", "folder",
    "display_name", "unit_name", "character",
]

filled = 0
for r in rows:
    if r.get("character_en", "").strip():
        filled += 1
        continue
    m = manifest_map.get(r["filename"], {})
    val = ""
    for k in CANDIDATE_KEYS:
        v = (m.get(k) or "").strip()
        if v and v.isascii():
            val = v
            break
    if val:
        r["character_en"] = val
        filled += 1

# Fallback: try Quria's NameResolver if still unfilled
if filled < len(rows):
    try:
        from quria.core.config import load_config
        from quria.core.name_resolver import NameResolver

        cfg = load_config(pathlib.Path("config.json"))
        resolver = NameResolver(cfg)
        for r in rows:
            if not r.get("character_en", "").strip():
                uid = r.get("unit_id", "").strip()
                jp = r.get("character_jp", "").strip()
                resolved = None
                for fn_name in ("resolve_en_name", "resolve_character_name", "resolve", "get_en_name"):
                    fn = getattr(resolver, fn_name, None)
                    if callable(fn):
                        try:
                            resolved = fn(uid)
                            if resolved:
                                break
                        except TypeError:
                            try:
                                resolved = fn(int(uid))
                                if resolved:
                                    break
                            except Exception:
                                pass
                if isinstance(resolved, str) and resolved.strip():
                    r["character_en"] = resolved.strip()
                    filled += 1
    except Exception as exc:
        print("NameResolver fallback skipped:", exc)

with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, fieldnames=fieldnames)
    w.writeheader()
    w.writerows(rows)

print(f"Filled character_en: {filled}/{len(rows)}")
