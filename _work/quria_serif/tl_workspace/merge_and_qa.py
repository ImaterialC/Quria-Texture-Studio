import argparse
import csv
import pathlib
import re
import shutil
import sys

sys.stdout.reconfigure(encoding="utf-8")

MASTER_CSV = pathlib.Path(r"_work\quria_serif\serif_master.csv")
BACKUP_CSV = pathlib.Path(r"_work\quria_serif\serif_master.pre_merge.bak.csv")
WS_DIR = pathlib.Path(r"_work\quria_serif\tl_workspace")
IN_DIR = WS_DIR / "batches_in"
OUT_DIR = WS_DIR / "batches_out"
STATUS_MD = WS_DIR / "README_STATUS.md"

JP_GUARD_RE = re.compile(r"[\u3040-\u309f\u30a0-\u30ff\u3400-\u4dbf\u4e00-\u9fff\u3000-\u303f\uff01-\uff60]")
PLACEHOLDER_RE = re.compile(r"^(?:TBD|TODO|N/A|\.\.\.|-)$", re.IGNORECASE)

GLOSSARY_CHECKS = [
    ("主さま -> Aruji-sama", re.compile(r"主さま"), re.compile(r"\bAruji-sama\b", re.IGNORECASE)),
    ("騎士くん/クン -> Kishi-kun", re.compile(r"騎士[くク][んン]"), re.compile(r"\bKishi-kun\b", re.IGNORECASE)),
    ("騎士さん -> Kishi-san", re.compile(r"騎士さん"), re.compile(r"\bKishi-san\b", re.IGNORECASE)),
    ("弟くん -> Otouto-kun", re.compile(r"弟くん"), re.compile(r"\bOtouto-kun\b", re.IGNORECASE)),
    ("美食殿 -> Gourmet Guild", re.compile(r"美食殿"), re.compile(r"Gourmet Guild", re.IGNORECASE)),
    ("ランドソル -> Landosol", re.compile(r"ランドソル"), re.compile(r"Landosol", re.IGNORECASE)),
    ("アストルム -> Astrum", re.compile(r"アストルム"), re.compile(r"Astrum", re.IGNORECASE)),
]


def validate_batch(in_path: pathlib.Path, out_path: pathlib.Path) -> tuple[str, dict[str, dict], list[str], list[str]]:
    in_rows = list(csv.DictReader(in_path.open("r", encoding="utf-8-sig", newline="")))
    expected = {r["filename"]: r for r in in_rows}

    if not out_path.is_file():
        return "PENDING", {}, [], []

    errors: list[str] = []
    warnings: list[str] = []
    parsed: dict[str, dict] = {}

    with out_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fields = [c.strip() for c in (reader.fieldnames or [])]
        if "filename" not in fields or "en_text" not in fields:
            errors.append(f"Missing required columns (got {fields}; need filename,en_text,lore_notes)")
            return "NEEDS_FIX", {}, errors, warnings

        for line_no, raw in enumerate(reader, 2):
            fn = (raw.get("filename") or "").strip()
            en = (raw.get("en_text") or "").strip()
            note = (raw.get("lore_notes") or "").strip()

            if not fn:
                errors.append(f"Line {line_no}: empty filename")
                continue
            if fn in parsed:
                errors.append(f"Line {line_no}: duplicate filename {fn}")
                continue
            if fn not in expected:
                errors.append(f"Line {line_no}: unexpected filename {fn}")
                continue
            if not en or PLACEHOLDER_RE.match(en):
                errors.append(f"{fn}: empty or placeholder en_text ({en!r})")
                continue
            if "\n" in en or "\r" in en:
                errors.append(f"{fn}: multiline en_text not allowed")
            if JP_GUARD_RE.search(en):
                errors.append(f"{fn}: raw Japanese/fullwidth char found in en_text -> {en}")

            jp = expected[fn]["jp_text"]
            for label, jp_pat, en_pat in GLOSSARY_CHECKS:
                if jp_pat.search(jp) and not en_pat.search(en):
                    warnings.append(f"{fn} [{label}]: JP={jp} | EN={en}")

            parsed[fn] = {"en_text": en, "lore_notes": note}

    missing = [fn for fn in expected if fn not in parsed]
    if missing:
        errors.append(f"Missing {len(missing)} rows (e.g. {', '.join(missing[:5])})")

    status = "DONE" if not errors else "NEEDS_FIX"
    return status, parsed, errors, warnings


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="Merge all QA-passed batches into _work/quria_serif/serif_master.csv")
    args = ap.parse_args()

    in_files = sorted(IN_DIR.glob("batch_*.csv"))
    if not in_files:
        print("No batch input files found. Run setup_tl_workspace.py first.")
        return

    merged_en: dict[str, dict] = {}
    board_rows = []
    done_count = 0
    total_rows_done = 0
    total_rows_all = 0

    for in_path in in_files:
        batch_id = in_path.name.split("_")[1]
        out_path = OUT_DIR / f"batch_{batch_id}_out.csv"
        in_count = sum(1 for _ in csv.DictReader(in_path.open("r", encoding="utf-8-sig", newline="")))
        total_rows_all += in_count

        status, parsed, errors, warnings = validate_batch(in_path, out_path)
        print(f"=== Batch {batch_id} ({in_path.name}) : {status} ({len(parsed)}/{in_count}) ===")
        for e in errors[:10]:
            print(f"  [ERROR] {e}")
        if len(errors) > 10:
            print(f"  [ERROR] ... (+{len(errors) - 10} more)")
        for w in warnings[:10]:
            print(f"  [WARN]  {w}")
        if len(warnings) > 10:
            print(f"  [WARN]  ... (+{len(warnings) - 10} more)")

        if status == "DONE":
            done_count += 1
            total_rows_done += len(parsed)
            merged_en.update(parsed)

        board_rows.append(
            f"| {batch_id} | `{in_path.name}` | `{out_path.name}` | {len(parsed)}/{in_count} | {len(errors)} | {len(warnings)} | **{status}** |"
        )

    STATUS_MD.write_text(
        "\n".join([
            "# Serif Parallel Translation Workspace — Live QA Board\n",
            f"- Completed batches: **{done_count}/{len(in_files)}** ({total_rows_done}/{total_rows_all} JP rows passed QA)\n",
            "| Batch | Input | Output | Rows | Errors | Glossary Warns | Status |",
            "| :---: | :--- | :--- | :---: | :---: | :---: | :---: |",
            *board_rows,
            "",
        ]),
        encoding="utf-8",
    )
    print(f"\nProgress: {done_count}/{len(in_files)} batches DONE ({total_rows_done}/{total_rows_all} rows)")
    print(f"Updated status board -> {STATUS_MD}")

    if args.apply and merged_en:
        shutil.copy2(MASTER_CSV, BACKUP_CSV)
        master_rows = list(csv.DictReader(MASTER_CSV.open("r", encoding="utf-8-sig", newline="")))
        fields = list(master_rows[0].keys())
        updated = 0
        for r in master_rows:
            fn = r["filename"]
            if fn in merged_en:
                r["en_text"] = merged_en[fn]["en_text"]
                if merged_en[fn]["lore_notes"]:
                    r["lore_notes"] = merged_en[fn]["lore_notes"]
                r["status"] = "EN_READY"
                updated += 1
        with MASTER_CSV.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(master_rows)
        print(f"Merged {updated} QA-passed rows into {MASTER_CSV} (backup -> {BACKUP_CSV})")
    elif args.apply:
        print("Nothing merged yet (0 batches with status DONE).")


if __name__ == "__main__":
    main()
