# Task: Translate PriconneRe-TL Serif Batch 04/08 (JP -> EN)

Target: English single-line gacha & ascension quote banners (`chara_serif_*.png`) for **Princess Connect! Re:Dive** (`ImaterialC/PriconneRe-TL`), rendered via `ImaterialC/Quria-Texture-Studio`.

## Attached Files (Read Both Before Translating)
1. `SHARED_GLOSSARY.md` — Project context, hard rules, and maintainer-approved canonical glossary from `PriconneRe-TL/docs/glossary/`.
2. `batch_04_123701-126901.csv` — **Batch 04** input table (**100 rows**, **30 units**, `unit_id` `123701`..`126901`).

## Non-Negotiable Rules
1. **Translate ALL 100 rows completely.** Zero omissions, zero summaries, zero `...` / `TBD` placeholders.
2. **Exact 1-to-1 row alignment:** Preserve every `filename` character-for-character and keep the exact row order of `batch_04_123701-126901.csv`.
3. **Lore-first, zero length cap:** Do NOT artificially shorten quotes to fit a texture box. Keep the full emotional nuance, character voice, and continuity across `Gacha Get` -> `3★→4★` -> `4★→5★` (and `1★→2★` / `2★→3★` / `5★→6★`).
4. **Canonical glossary compliance:** Strictly follow `SHARED_GLOSSARY.md` (especially `Aruji-sama`, `Kishi-kun`, `Kishi-san`, `Otouto-kun`, and approved character/world spellings).
5. **Zero raw Japanese (`UNMAPPED_TEXT` guardrail):** `en_text` must contain ZERO Hiragana, Katakana, Kanji, or fullwidth Japanese punctuation (`。`, `、`, `！`, `？`, `【`, `】`, `「`, `」`). Keep expressive ASCII/symbol flourishes (`♪`, `★`, `☆`, `♡`, `♥`, `...`, `—`, `~`) where they fit the character's line.
6. **Single-line output:** No newline characters inside `en_text`.

## Deliverable Format
Return a downloadable CSV file named **`batch_04_out.csv`** (UTF-8, standard RFC-4180 CSV quoting) — or if file export is unavailable, output ONE complete fenced `csv` code block ready to save directly as `batch_04_out.csv` — with **EXACTLY these 3 columns**:

```csv
filename,en_text,lore_notes
```

- `filename`: exact match from `batch_04_123701-126901.csv`.
- `en_text`: final polished, single-line English quote.
- `lore_notes`: brief note ONLY when relevant (e.g., canonical term applied, pun/dialect adaptation, or ambiguous nuance worth human review); otherwise leave empty `""`.

After generating `batch_04_out.csv`, add a concise 3-5 bullet **QA & Review Notes** list (in Indonesian or English) flagging ONLY lines with tricky puns, dialect choices, or lore edge cases that deserve a quick human glance.
