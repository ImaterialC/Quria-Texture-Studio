# Quria: PriconneRe:TL Texture Studio — by Cornelia — Serif Coverage Report

- Generated: `2026-12-15 04:52:55 UTC`
- Detected DB Schema: `MODIFIED_EN_JP`
- Pillow available: `True`
- Total JP datamined Serif textures scanned: **1277**
- Serif draft renderer: **759** rendered into `reports/Draft_Rendered/` (font: `georgiab.ttf`)
- Unmapped Serif text guardrail hits: **1** (fill `unmapped_serifs.csv` or `serif_overrides.json`)

## JP and EN pairs

1037 pairs, 519 matched variants. EXACT=606, PAD=10, REFRAME=0, SQUEEZE=30, DIMENSION_MISMATCH=391, EMPTY=0. Suspected two-line=145.

See [dimension_audit.csv](dimension_audit.csv) for every source. Two-line flags overlap the size counts.

## Triage Summary

| Bucket | Count | Action / Destination |
|---|---:|---|
| EXISTING | 518 | Matching organized EN assets |
| EXACT_MATCH | 0 | Lossless staging for Global/ |
| `MISSING_MASTER` | 758 | Verified EN serif mapped (759 rendered in `reports/Draft_Rendered/`) -> promote to `Re_Image/` (zero fan-out) |
| `UNMAPPED_TEXT` | 0 | Guardrail blocked (never renders raw JP or `catch_copy`); JP ref in `reports/Missing_Masters/` & template in `unmapped_serifs.csv` |
| `SPECIAL_STYLE_REVIEW` | 1 | Logged in `special_style_review.csv` |

## Variant Breakdown

| Variant | Role | Count |
|---|---|---:|
| `base` | Gacha Get | 354 |
| `01` | 1★→2★ | 61 |
| `02` | 2★→3★ | 82 |
| `03` | 3★→4★ | 354 |
| `04` | 4★→5★ | 354 |
| `05` | 5★→6★ | 72 |
