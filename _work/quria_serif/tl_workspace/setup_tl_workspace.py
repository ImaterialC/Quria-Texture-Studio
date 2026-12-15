import csv
import pathlib
import sys

sys.stdout.reconfigure(encoding="utf-8")

MASTER_CSV = pathlib.Path(r"_work\quria_serif\serif_master.csv")
GLOSSARY_DIR = pathlib.Path(r"C:\[Gacha]\PriconneRe-TL\docs\glossary")
WS_DIR = pathlib.Path(r"_work\quria_serif\tl_workspace")
GLOSSARY_SNAPSHOT_DIR = WS_DIR / "glossary_snapshot"
IN_DIR = WS_DIR / "batches_in"
OUT_DIR = WS_DIR / "batches_out"
PROMPT_DIR = WS_DIR / "prompts"
SHARED_GLOSSARY = WS_DIR / "SHARED_GLOSSARY.md"
STATUS_MD = WS_DIR / "README_STATUS.md"

MAX_ROWS_PER_BATCH = 100
FENCE = "`" * 3

SERIF_HOUSE_RULES = """# PriconneRe-TL x Quria Serif — Shared Localization & Glossary Reference

## 1. Project & Asset Context
- Target: `ImaterialC/PriconneRe-TL` (`Alpha/Serif`) rendered by `ImaterialC/Quria-Texture-Studio`.
- Asset type: Single-line Japanese gacha acquisition (`Gacha Get`) and star ascension (`1★→2★` .. `5★→6★`) quote banners (`chara_serif_<unit_id>[_<nn>].png`).
- Output feeds `sources.serif_dictionary` in Quria, which renders the single-line English quote directly onto the texture canvas.

## 2. Hard Localization Rules
1. **Lore-first, zero artificial shortening:** Never trim, summarize, or drop meaning/nuance to "fit a canvas." Quria handles scaling and horizontal fit automatically.
2. **Zero raw Japanese script (`UNMAPPED_TEXT` guardrail):** `en_text` MUST contain zero Hiragana, Katakana, Kanji, or fullwidth Japanese punctuation (`。`, `、`, `！`, `？`, `【`, `】`, `「`, `」`, fullwidth alphanumerics).
   - Allowed expressive symbols: `♪`, `★`, `☆`, `♡`, `♥`, `...`, `—`, `~`, `!`, `?`, standard ASCII quotes `"..."`.
3. **Preserve character voice & quirks:** Match each character's canonical Princess Connect! Re:Dive personality and speech habits across all of their star-up lines in the batch (e.g., Maho's polite Kyoto-princess warmth, Miyako's `~nano` pudding obsession, Tamaki's cat puns/`nya`, Ninon's enthusiastic ninja phrasing, Lului's lisp, Precia's short fragmented phrasing, Nephi Nela's archaic courtly speech, Chieru's `Chierun`, Satsuki's delinquent swagger, Suzuna's gyaru slang, Misora's playful `★` / `dorururu~n★`, etc.).
4. **Strictly obey the PriconneRe-TL Canonical Glossary below** (maintainer-approved ballots from `PriconneRe-TL/docs/glossary/`). Do NOT revert canonical honorifics/titles to generic Crunchyroll equivalents when a canonical decision exists below (e.g., Kokkoro `主さま` -> `Aruji-sama`, Yui/Hiyori/Eris `騎士くん/クン` -> `Kishi-kun`, Tsumugi/Misora/Lind `騎士さん` -> `Kishi-san`, Shizuru `弟くん` -> `Otouto-kun`).
5. **Guilds & World Terms:**
   - `【美食殿】` -> `Gourmet Guild`
   - `【リッチモンド商工会】` -> `Richmond Commerce Association`
   - `ランドソル` -> `Landosol`
   - `アストルム` -> `Astrum`
   - `リトルリリカル` -> `Little Lyrical`
   - `ジオ・ゲヘナ` -> `Geo Gehenna` / `ジオ・ニヴルヘル` -> `Geo Niflheim`
   - `ＢＢ団` -> `BB Brigade` (or `BB Dan` if already canonical in glossary below; check section 3)
   - `チェンジ・プリンセスフォーム！` -> `Change: Princess Form!`
   - `麦しゅわ` -> `ale` (keep consistent across Yukari's lines)

---

## 3. Canonical Glossary Snapshot from `PriconneRe-TL/docs/glossary/`
"""


def build_shared_glossary() -> list[str]:
    parts = [SERIF_HOUSE_RULES]
    loaded = []
    glossary_files = sorted(GLOSSARY_DIR.glob("*.md")) if GLOSSARY_DIR.is_dir() else []
    if not glossary_files:
        glossary_files = sorted(GLOSSARY_SNAPSHOT_DIR.glob("*.md")) if GLOSSARY_SNAPSHOT_DIR.is_dir() else []
    if glossary_files:
        for md in glossary_files:
            text = md.read_text(encoding="utf-8", errors="replace").strip()
            parts.append(f"\n### Source: `docs/glossary/{md.name}`\n\n{text}\n")
            loaded.append(md.name)
    else:
        parts.append("\n*(WARNING: Local glossary directory not found at C:\\[Gacha]\\PriconneRe-TL\\docs\\glossary)*\n")
    SHARED_GLOSSARY.write_text("\n".join(parts), encoding="utf-8")
    return loaded


def build_prompt_text(batch_num: int, total_batches: int, in_name: str, out_name: str, rows: list[dict]) -> str:
    u0, u1 = rows[0]["unit_id"], rows[-1]["unit_id"]
    units = sorted({r["unit_id"] for r in rows})
    return (
        f"# Task: Translate PriconneRe-TL Serif Batch {batch_num:02d}/{total_batches:02d} (JP -> EN)\n\n"
        "Target: English single-line gacha & ascension quote banners (`chara_serif_*.png`) for **Princess Connect! Re:Dive** (`ImaterialC/PriconneRe-TL`), rendered via `ImaterialC/Quria-Texture-Studio`.\n\n"
        "## Attached Files (Read Both Before Translating)\n"
        "1. `SHARED_GLOSSARY.md` — Project context, hard rules, and maintainer-approved canonical glossary from `PriconneRe-TL/docs/glossary/`.\n"
        f"2. `{in_name}` — **Batch {batch_num:02d}** input table (**{len(rows)} rows**, **{len(units)} units**, `unit_id` `{u0}`..`{u1}`).\n\n"
        "## Non-Negotiable Rules\n"
        f"1. **Translate ALL {len(rows)} rows completely.** Zero omissions, zero summaries, zero `...` / `TBD` placeholders.\n"
        f"2. **Exact 1-to-1 row alignment:** Preserve every `filename` character-for-character and keep the exact row order of `{in_name}`.\n"
        "3. **Lore-first, zero length cap:** Do NOT artificially shorten quotes to fit a texture box. Keep the full emotional nuance, character voice, and continuity across `Gacha Get` -> `3★→4★` -> `4★→5★` (and `1★→2★` / `2★→3★` / `5★→6★`).\n"
        "4. **Canonical glossary compliance:** Strictly follow `SHARED_GLOSSARY.md` (especially `Aruji-sama`, `Kishi-kun`, `Kishi-san`, `Otouto-kun`, and approved character/world spellings).\n"
        "5. **Zero raw Japanese (`UNMAPPED_TEXT` guardrail):** `en_text` must contain ZERO Hiragana, Katakana, Kanji, or fullwidth Japanese punctuation (`。`, `、`, `！`, `？`, `【`, `】`, `「`, `」`). Keep expressive ASCII/symbol flourishes (`♪`, `★`, `☆`, `♡`, `♥`, `...`, `—`, `~`) where they fit the character's line.\n"
        "6. **Single-line output:** No newline characters inside `en_text`.\n\n"
        "## Deliverable Format\n"
        f"Return a downloadable CSV file named **`{out_name}`** (UTF-8, standard RFC-4180 CSV quoting) — or if file export is unavailable, output ONE complete fenced `csv` code block ready to save directly as `{out_name}` — with **EXACTLY these 3 columns**:\n\n"
        f"{FENCE}csv\n"
        "filename,en_text,lore_notes\n"
        f"{FENCE}\n\n"
        f"- `filename`: exact match from `{in_name}`.\n"
        "- `en_text`: final polished, single-line English quote.\n"
        '- `lore_notes`: brief note ONLY when relevant (e.g., canonical term applied, pun/dialect adaptation, or ambiguous nuance worth human review); otherwise leave empty `""`.\n\n'
        f"After generating `{out_name}`, add a concise 3-5 bullet **QA & Review Notes** list (in Indonesian or English) flagging ONLY lines with tricky puns, dialect choices, or lore edge cases that deserve a quick human glance.\n"
    )


def main() -> None:
    IN_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PROMPT_DIR.mkdir(parents=True, exist_ok=True)

    rows = list(csv.DictReader(MASTER_CSV.open("r", encoding="utf-8-sig", newline="")))
    needs_visual = [r for r in rows if r.get("status") == "NEEDS_VISUAL_CHECK"]
    if needs_visual:
        print(f"WARNING: {len(needs_visual)} rows still marked NEEDS_VISUAL_CHECK in {MASTER_CSV}!")
        print("Apply Sheet-2 fixes first (or replace serif_master.csv with serif_master_jp_clean.csv).")

    todo = [r for r in rows if r.get("status") != "EN_READY_RERENDER"]
    loaded_glossary = build_shared_glossary()

    unit_groups: dict[str, list[dict]] = {}
    for r in todo:
        unit_groups.setdefault(r["unit_id"], []).append(r)

    batches: list[list[dict]] = []
    cur: list[dict] = []
    for uid in sorted(unit_groups.keys()):
        grp = unit_groups[uid]
        if cur and len(cur) + len(grp) > MAX_ROWS_PER_BATCH:
            batches.append(cur)
            cur = []
        cur.extend(grp)
    if cur:
        batches.append(cur)

    for old in IN_DIR.glob("batch_*.csv"):
        old.unlink()
    for old in PROMPT_DIR.glob("prompt_batch_*.md"):
        old.unlink()

    status_lines = [
        "# Serif Parallel Translation Workspace — Status Board\n",
        f"- Source master: `{MASTER_CSV}` ({len(rows)} total rows: {len(todo)} JP to translate + {len(rows) - len(todo)} EN ready to re-render)",
        f"- Shared glossary: `SHARED_GLOSSARY.md` (loaded {len(loaded_glossary)} files from `PriconneRe-TL/docs/glossary/`)",
        "- Parallel workflow: Open 1 new Gemini/GPT tab per batch -> attach `SHARED_GLOSSARY.md` + `batches_in/<batch>.csv` -> paste `prompts/<prompt>.md` -> save result to `batches_out/batch_XX_out.csv`.\n",
        "| Batch | Unit Range | Units | Rows | Input CSV | Prompt | Output Target | Status |",
        "| :---: | :---: | :---: | :---: | :--- | :--- | :--- | :---: |",
    ]

    in_fields = ["filename", "unit_id", "variant_label", "character_en", "character_jp", "jp_text"]
    for idx, b_rows in enumerate(batches, 1):
        u0, u1 = b_rows[0]["unit_id"], b_rows[-1]["unit_id"]
        in_name = f"batch_{idx:02d}_{u0}-{u1}.csv"
        out_name = f"batch_{idx:02d}_out.csv"
        prompt_name = f"prompt_batch_{idx:02d}.md"

        with (IN_DIR / in_name).open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=in_fields)
            w.writeheader()
            for r in b_rows:
                w.writerow({k: r.get(k, "") for k in in_fields})

        (PROMPT_DIR / prompt_name).write_text(
            build_prompt_text(idx, len(batches), in_name, out_name, b_rows),
            encoding="utf-8",
        )

        out_exists = (OUT_DIR / out_name).is_file()
        st = "UPLOADED (RUN QA)" if out_exists else "PENDING"
        units_n = len({r["unit_id"] for r in b_rows})
        status_lines.append(
            f"| {idx:02d} | `{u0}..{u1}` | {units_n} | {len(b_rows)} | `batches_in/{in_name}` | `prompts/{prompt_name}` | `batches_out/{out_name}` | {st} |"
        )

    STATUS_MD.write_text("\n".join(status_lines) + "\n", encoding="utf-8")
    print(f"Glossary files merged ({len(loaded_glossary)}): {', '.join(loaded_glossary)}")
    print(f"Created {len(batches)} parallel batches in {WS_DIR}")
    print(f"Status board -> {STATUS_MD}")


if __name__ == "__main__":
    main()
