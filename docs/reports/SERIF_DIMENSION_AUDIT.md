# Serif dimension audit and review guide

On 2026-12-14, the offline audit found 519 matching EN variants among 1,277 JP files. Only **26** qualify for lossless export under the two-pixel rule. The remaining 758 JP files have no matching English image. No external Global datamine was configured.

> Baseline note: These real-data counts are the 2026-12-14 pre-25%-floor snapshot. They are intentionally not recomputed in this remote patch and should be refreshed after pulling the updated branch locally.

## Revised single-line audit

The revised offline run measured the same 519 pairs and 758 missing English images. It staged 26 lossless files for add-only Global promotion and 292 transformed files for Re_Image review. Of the transformed files, 167 are width squeezes and 125 are two-line unwraps. No verified replacement text was configured, so this run generated no text drafts. SHA-256 hashes of all 1,802 JP and EN PNGs matched before and after the run. Promotion was a dry run.

Whole-image bounds were unchanged for every pair at alpha cutoffs 0, 1, 2, 4, 8 and 16. The original 167 near-100% squeezes and 96 width overflows therefore cannot be attributed to invisible edge residue in this dataset.

The outer pixel perimeter contains 833,572 pixels. Of these, 753,793 are transparent, 11,662 have alpha 1–16, 66,274 have alpha 17–254 and 1,843 are opaque. Alpha 1–8 accounts for 6,142 perimeter pixels. These faint pixels coexist with real strokes at the same edges.

Rei `100301_02` has raw bounds 1,024 × 32. Even fully opaque pixels span 1,018 × 31, exceeding the 508 × 28 usable area. Removing translucent pixels would still require less than 50% width and leave insufficient vertical clearance. It remains held for verified English.

The review path uses an alpha cutoff of 8 to locate visible bounds. It removes a faint outer region only when a transparent row or column separates it from retained ink. Connected antialiasing remains intact. This conservative rule recovers no whole-image bounds in the current dataset. Raw bounds continue to control every lossless Global decision.

| Outcome among 145 suspected images | Count |
|---|---:|
| Unwrapped at full width | 72 |
| Unwrapped at 70% to below 100% | 10 |
| Unwrapped at 50% to below 70%, warning required | 43 |
| Held because a band exceeds usable height | 17 |
| Held because width needs below 50% | 2 |
| Held because no safe horizontal gap exists | 1 |

A safe separation is available in 144 files at alpha 8. The additional separator compared with raw alpha is `111301` at row 31, with four faint pixels and maximum alpha 7. The implementation prefers fully transparent rows and removes at most the selected separator row. Retained bands use raw alpha bounds. The stitched space is one quarter of the taller band's height, rounded to a minimum of one pixel.

`113701_04` has touching lines, with the weakest intervening row reaching alpha 56. `108901_04` and `110601_03` exceed the width floor. They remain held for text.

Stitched images stage under `reports/Unwrapped_Review/`. Width changes and isolated edge cleanup stage under `reports/Squeezed_Review/`. Both routes promote only to `Re_Image/<Character>/`. Verified text drafts remain under `reports/Draft_Rendered/`.

An explicit `serif_overrides.json` correction takes priority over reusable pixels. Dictionary text is a fallback when pixels cannot be reused. If verified text exceeds the calibrated vertical fit or 25% width floor, `TEXT_TOO_LONG` blocks promotion and a rerun removes earlier staging for that asset; the renderer flags layout review rather than asking translators to shorten lore-accurate text. The original remains available as a preview.

Missing and held gallery cards provide EN Serif and optional JP fields. **Download Serif Translations CSV** exports UTF-8 CSV with `filename`, `unit_id`, `variant`, `en_text` and `jp_text`. Configure this file as `sources.serif_dictionary` and rerun. Fields are quoted, embedded quotes are escaped, and blank English rows are omitted. No character budget is imposed: translations follow lore and reference accuracy, while rendering checks vertical fit and the 25% width-only squash floor. A dictionary entry alone leaves a successful stitch intact. Use **Add / Edit EN Serif Text…** in the GUI for an explicit override.

The gallery, manifest and GUI separate EN source from active patch status and show the diagnosis, raw and visible bounds, and next step. Validation reproduces reviewed pixels. Promotion repeats the same check and rejects changed pixels, changed sources, incorrect staging and stale output.

The baseline matrix and classifications below are retained for comparison.

## Measured canvases

The rows are JP targets and the columns are EN sources. Each cell counts one pair per matching unit and variant. This snapshot contains no duplicate keys.

| JP target | 256×32 | 512×32 | 512×64 | 1024×32 | 1024×64 | Total |
|---|---:|---:|---:|---:|---:|---:|
| 512×32 | 0 | 26 | 4 | 30 | 0 | 60 |
| 512×64 | 1 | 86 | 31 | 65 | 1 | 184 |
| 1024×32 | 0 | 10 | 11 | 45 | 2 | 68 |
| 1024×64 | 0 | 21 | 74 | 73 | 39 | 207 |
| Total | 1 | 143 | 120 | 213 | 42 | 519 |

By canvas alone, 141 sizes matched, 265 EN canvases were smaller on at least one axis and no larger on the other, and 113 were oversized. None of the oversized sources supported lossless trimming. Six additional loose EN files had no JP counterpart and are outside the matrix.

## Export decisions

Count every pixel with nonzero alpha when computing ink bounds. Leave two transparent pixels on each side of the JP target. Evaluate this even when source and target dimensions match.

| Result | Crunchyroll | Loose root | Total |
|---|---:|---:|---:|
| Exact byte copy | 0 | 4 | 4 |
| Transparent padding | 22 | 0 | 22 |
| Transparent trim and center | 0 | 0 | 0 |
| Horizontal squeeze for review | 159 | 8 | 167 |
| Insufficient vertical margin | 208 | 5 | 213 |
| True overflow | 113 | 0 | 113 |
| Total | 502 | 17 | 519 |

Of the 141 equal canvases, 129 lack vertical clearance and 8 need a width adjustment. Of the 265 smaller canvases, 159 need a width adjustment and 84 lack vertical clearance. The 167 squeeze candidates retain 99.21875% to approximately 99.804% of the ink width. None fall below the 70% warning threshold.

Of the 113 overflows, 17 are too tall and 96 require a width scale below 50%. For example, Hiyori `100101_01` has 512×64 EN ink on a 1024×32 JP target. Reducing width cannot fix its height.

**Suspected two-line images** overlap these totals. The detector flagged 145 Crunchyroll images, including Hiyori. Of those, 127 lack vertical clearance and 18 overflow. It looks for two substantial bands at least eight rows high separated by an empty or nearly empty gap. Faint pixels, dots and punctuation alone should not form a second line. Touching lines can escape this heuristic. Review the flagged originals visually.

## Reproducing the review

1. Run the offline Serif pipeline with the shared JP and translation roots. Check `reports/dimension_audit.csv` for every matching pair and `reports/manifest.csv` for the selected action per JP variant. A separate staging directory was used for this audit. SHA-256 hashes of the source PNGs matched before and after the run.
2. Check reference provenance per variant. Quria tries the external original, repository `Global/`, then read-only `Crunchyroll/`. A valid loose manual correction takes priority for its own variant. In incremental mode an organized installed asset is checked first. `Manual/`, `Re_Color/` and `Re_Image/` never supply reference masters.
3. Inspect `Staged_Exact_Match/` for lossless copies and centered ink. Disabling `pad_canvas` holds padding and reframing for review. Width-only LANCZOS transformations go to `reports/Squeezed_Review/`. The measured width factor is `(jp_w - 4) / ink_w`. Height remains unchanged.
4. Use the Dim Mismatch and Suspected two-line filters in the GUI or gallery. Supply verified English text for the exact variant in `serif_overrides.json` or fill the `en_text` column in a **copy** of `unmapped_serifs.csv` configured as `sources.serif_dictionary`. Rerun to generate replacements under `reports/Draft_Rendered/`. This snapshot supplied no verified replacements.
5. Review each draft on its JP canvas. Rendering flattens line breaks and uses the full calibrated font height that fits within the two-pixel vertical margin. It then applies width-only LANCZOS scaling, never vertical scaling, down to 25% retained width. Anything below 70% carries a visual-review warning. Text that still exceeds the 25% floor is held for layout review; do not shorten lore-accurate translations to meet a character budget. A held original stays out of automatic Global export.
6. Validate, preview promotion and review any existing organized copies. Explicit promotion adds lossless files to `Global/<Character>/` and approved squeezed or rendered files to `Re_Image/<Character>/`. No source was promoted in the real-data audit.
