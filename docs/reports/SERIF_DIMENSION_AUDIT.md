# Serif dimension audit and review guide

On 2026-12-14, the offline audit found 519 matching EN variants among 1,277 JP files. Only **26** qualify for lossless export under the two-pixel rule. The remaining 758 JP files have no matching English image. No external Global datamine was configured.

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
5. Review each draft on its JP canvas. Rendering flattens line breaks, steps down to a 16 px font on 32 px canvases or 20 px on 64 px canvases, then squeezes width only if necessary. Anything below 70% carries a warning. Text that needs less than 50% must be shortened. A held original stays out of automatic Global export.
6. Validate, preview promotion and review any existing organized copies. Explicit promotion adds lossless files to `Global/<Character>/` and approved squeezed or rendered files to `Re_Image/<Character>/`. No source was promoted in the real-data audit.
