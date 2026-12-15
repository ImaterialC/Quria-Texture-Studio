# Quria: PriconneRe:TL Texture Studio — by Cornelia — Serif Coverage Report

- Generated: `2026-12-13 17:57:10 UTC`
- Detected DB Schema: `MODIFIED_EN_JP`
- Pillow available: `True`
- Total JP datamined Serif textures scanned: **1277**
- Serif draft renderer: **0** rendered into `reports/Draft_Rendered/` (font: `none`)
- Unmapped Serif text guardrail hits: **871** (fill `unmapped_serifs.csv` or `serif_overrides.json`)

## Triage Summary

| Bucket | Count | Action / Destination |
|---|---:|---|
| `EXISTING` | 0 | Exact dimensions in organized provenance |
| `EXACT_MATCH` | 406 | 0 staged for add-only Global export |
| `MISSING_MASTER` | 0 | Verified EN serif mapped (0 rendered in `reports/Draft_Rendered/`) -> promote to `Re_Image/` (zero fan-out) |
| `UNMAPPED_TEXT` | 758 | Guardrail blocked (never renders raw JP or `catch_copy`); JP ref in `reports/Missing_Masters/` & template in `unmapped_serifs.csv` |
| `SPECIAL_STYLE_REVIEW` | 113 | Logged in `special_style_review.csv` |

## Source dimensions

- EXACT: 141
- OVERFLOW: 113
- PAD: 265

## Variant Breakdown

| Variant | Role | Count |
|---|---|---:|
| `base` | Gacha Get | 354 |
| `01` | 1★→2★ | 61 |
| `02` | 2★→3★ | 82 |
| `03` | 3★→4★ | 354 |
| `04` | 4★→5★ | 354 |
| `05` | 5★→6★ | 72 |
