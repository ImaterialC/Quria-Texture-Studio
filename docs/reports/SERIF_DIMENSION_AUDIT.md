# Serif dimension audit and review guide

## Current zero-margin fit policy

The Serif pipeline uses the complete JP canvas: the usable area is exactly \`(jp_w, jp_h)\`, with a forced border margin of **0 px**. A valid rendered PNG has a non-empty alpha box wholly inside \`(0, 0, jp_w, jp_h)\`; ink may touch any canvas edge without being clipped or rejected.

### Lossless Global staging

Only these single-line, no-resampling cases may enter \`Staged_Exact_Match/\` and then \`Global/\`:

- \`EXACT\`: EN and JP canvas dimensions are identical and the source is not suspected two-line. The PNG is copied byte-for-byte.
- \`PAD\`: EN height equals JP height and EN width is smaller. The original pixels are horizontally centered on the full JP canvas without scaling.
- \`REFRAME\`: EN height equals JP height and EN width is larger, but the raw non-transparent ink width is no greater than \`jp_w\`. Transparent excess is trimmed and the retained pixels are centered without resampling.

No enlarged, width-squeezed, unwrapped, edge-cleaned, or otherwise transformed PNG can enter \`Global/\`. \`Manual/\` and \`Crunchyroll/\` remain strictly read-only.

### Three-stage Re_Image waterfall

Every other fit, including \`en_h != jp_h\`, width squeezes, two-line unwraps, isolated edge cleanup, and fresh \`layout.py\` drafts, is written only to review staging and can promote only to \`Re_Image/<Character>/\`.

For cropped ink dimensions \`ink_w × ink_h\`, first calculate the proportional full-height width:

\`w_full = ink_w × (jp_h / ink_h)\`

1. **Stage 1 — full target height:** resize proportionally to \`jp_h\`. If \`w_full <= jp_w\`, center the ink with \`height_ratio = 1.00\` and \`scale_x = 1.00\`.
2. **Stage 2 — width-only squash:** if \`jp_w < w_full <= 10 × jp_w\`, keep full target height and LANCZOS-squash width to \`jp_w\`. Retained width \`scale_x\` is in \`[0.10, 1.00)\`.
3. **Stage 3 — uniform scale plus 10% width squash:** if \`10 × jp_w < w_full <= 20 × jp_w\`, set \`height_ratio = (10 × jp_w) / w_full\`, bounded from 1.00 down to 0.50, resize proportionally to \`max(1, round(jp_h × height_ratio))\`, then squash width to \`jp_w\` with \`scale_x = 0.10\`.

If \`w_full > 20 × jp_w\`, the pipeline still creates a centered **\`OVER_LIMIT_PROPOSAL\`** PNG at \`max(1, round(jp_h × 0.50))\` height and \`jp_w\` width. Its \`scale_x\` is below 0.10, \`height_ratio\` is the rounded 50%-height ratio, \`limit_exceeded=True\`, and \`problem=OVER_LIMIT_PROPOSAL\`. This is a visual proposal for gallery/GUI inspection, not an automatic fit. Bulk \`promote()\` skips it by default; a deliberate single-item approval can promote it after QA, and an explicit \`serif_overrides.json\` replacement can be rendered and reviewed instead of reusing the original artwork.

### Recorded fit metrics and QA

- \`scale_x\` / \`scale_x_percent\` / **Squash**: retained width after the proportional height fit.
- \`resize_scale\` / \`resize_percent\` / **Resize**: for transformed EN ink, \`final_ink_height / source_ink_height\`; for a fresh layout draft, the \`height_ratio\` relative to full JP height.
- \`height_ratio\`: final ink height divided by \`jp_h\`.

The manifest, GUI and gallery expose all three metrics. A warning badge is shown when \`scale_x < 0.70\` or \`height_ratio < 1.00\`; \`OVER_LIMIT_PROPOSAL\` has a red badge. Staged/draft captions place both Squash and Resize immediately after the output dimensions. Each Serif image caption includes compact Local and Repo copy controls. Repo URLs are derived offline from the local \`.git/HEAD\` and \`.git/config\` origin; files without a detectable GitHub origin remain Local-only.

\`verify_serif_output()\` checks full-canvas bounds, reproduces the deterministic transform or draft pixels, validates all fit metrics, and enforces the lossless-only Global gate. Validation and promotion never modify \`Manual/\` or \`Crunchyroll/\`.

## Historical baseline note — 2026-12-14

The following counts and matrix are the dated **pre-zero-margin / pre-10%-and-50%-waterfall** offline snapshot. They are retained as historical evidence only; they are not current thresholds or a claim about a refreshed local run.

> Baseline note: These real-data counts are the 2026-12-14 pre-25%-floor snapshot. They are intentionally not recomputed in this remote patch and should be refreshed after pulling the updated branch locally.

The offline audit found 519 matching EN variants among 1,277 JP files. The former two-pixel-margin rule classified 26 as lossless candidates. The remaining 758 JP files had no matching English image. No external Global datamine was configured.

### Historical 25%-floor analysis

The earlier offline run staged 26 lossless files for add-only Global promotion and 292 transformed files for Re_Image review. Of the transformed files, 167 were width squeezes and 125 were two-line unwraps. No verified replacement text was configured, so that snapshot generated no text drafts. SHA-256 hashes of all 1,802 JP and EN PNGs matched before and after the run. Promotion was a dry run.

Whole-image bounds were unchanged for every pair at alpha cutoffs 0, 1, 2, 4, 8 and 16. The original 167 near-100% squeezes and 96 width overflows therefore could not be attributed to invisible edge residue in that historical dataset.

The outer pixel perimeter contained 833,572 pixels: 753,793 transparent, 11,662 with alpha 1–16, 66,274 with alpha 17–254 and 1,843 opaque. Alpha 1–8 accounted for 6,142 perimeter pixels. These faint pixels coexisted with real strokes at the same edges.

Rei \`100301_02\` had raw bounds 1,024 × 32. Even fully opaque pixels spanned 1,018 × 31, exceeding the former 508 × 28 usable area. Removing translucent pixels would still have required less than 50% width and left insufficient vertical clearance. It remains a useful historical example for reviewing the newer visual-proposal path.

The former review path used an alpha cutoff of 8 to locate visible bounds. It removed a faint outer region only when a transparent row or column separated it from retained ink. Connected antialiasing remained intact. Raw bounds controlled every former lossless Global decision.

| Outcome among 145 suspected images | Count |
|---|---:|
| Unwrapped at full width | 72 |
| Unwrapped at 70% to below 100% | 10 |
| Unwrapped at 50% to below 70%, warning required | 43 |
| Held because a band exceeds usable height | 17 |
| Held because width needs below 50% | 2 |
| Held because no safe horizontal gap exists | 1 |

A safe separation was available in 144 files at alpha 8. The additional separator compared with raw alpha was \`111301\` at row 31, with four faint pixels and maximum alpha 7. The former implementation preferred fully transparent rows and removed at most the selected separator row. Retained bands used raw alpha bounds. The stitched space was one quarter of the taller band's height, rounded to a minimum of one pixel.

\`113701_04\` had touching lines, with the weakest intervening row reaching alpha 56. \`108901_04\` and \`110601_03\` exceeded the old width floor. These remain historical review examples; the current pipeline produces a visual proposal whenever the new 10%/50% bounds permit one.

### Historical measured canvases

The rows are JP targets and the columns are EN sources. Each cell counts one pair per matching unit and variant. This dated snapshot contains no duplicate keys.

| JP target | 256×32 | 512×32 | 512×64 | 1024×32 | 1024×64 | Total |
|---|---:|---:|---:|---:|---:|---:|
| 512×32 | 0 | 26 | 4 | 30 | 0 | 60 |
| 512×64 | 1 | 86 | 31 | 65 | 1 | 184 |
| 1024×32 | 0 | 10 | 11 | 45 | 2 | 68 |
| 1024×64 | 0 | 21 | 74 | 73 | 39 | 207 |
| Total | 1 | 143 | 120 | 213 | 42 | 519 |

By canvas alone, 141 sizes matched, 265 EN canvases were smaller on at least one axis and no larger on the other, and 113 were oversized. Six additional loose EN files had no JP counterpart and were outside the matrix.

### Reproducing the current review

1. Run the offline Serif pipeline with the shared JP and translation roots. Check \`reports/dimension_audit.csv\` for every matching pair and \`reports/manifest.csv\` for the selected action, Local/Repo metadata and fit metrics. SHA-256 hashes of source PNGs must remain unchanged.
2. Check reference provenance per variant. Quria tries the external original, repository \`Global/\`, then read-only \`Crunchyroll/\`. A valid loose manual correction takes priority for its own variant. In incremental mode an organized installed asset is checked first. \`Manual/\` and \`Crunchyroll/\` never supply writable destinations.
3. Inspect \`Staged_Exact_Match/\` for byte-identical copies, full-height horizontal padding, and transparent trim/center. Only \`EXACT\`, \`PAD\` and \`REFRAME\` may enter this directory. Disabling \`pad_canvas\` holds PAD/REFRAME candidates.
4. Inspect \`reports/Squeezed_Review/\`, \`reports/Unwrapped_Review/\` and \`reports/Draft_Rendered/\`. Every transformed EN asset and fresh draft uses the same 10%-width / 50%-height waterfall. Use the Dim Mismatch, Suspected two-line, Squeezed and Over-limit filters in the GUI/gallery.
5. Review \`OVER_LIMIT_PROPOSAL\` cards visually. Their pixels are deterministically reproducible and QA-valid, but bulk promotion skips them. Use a deliberate single-item approval only after review, or add an explicit \`serif_overrides.json\` replacement and rerun. Do not silently treat a proposal as an automatic fit.
6. Confirm captions show \`Squash XX.X%\` and \`Resize XX.X%\`, and use Local/Repo to copy the exact local path or raw GitHub URL. Validate, preview promotion and review any existing organized copies. Approved lossless files go to \`Global/<Character>/\`; reviewed transforms and rendered drafts go to \`Re_Image/<Character>/\`. No source in \`Manual/\` or \`Crunchyroll/\` is modified.
