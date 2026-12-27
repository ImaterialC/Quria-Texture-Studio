# Name + VA calibration experiment

Round 6A remains the default for both Name QC and production drafts. This offline
experiment has no activation, promotion or PR step. It does not use the Serif renderer.

## Running the experiment during the evaluation phase

Run from the checkout with the package installed or set `$env:PYTHONPATH = "src"`.
Use a single process for each experiment directory.

```powershell
quria calibrate-name --config config.json --offline
```

The command reads the archived Name QC run
`<name work dir>/reports/QC/runs/20261213T192448Z-hpbcfw0l`. Use
`--baseline-run <directory>` for a relocated copy. The archived manifest and
`run.json` are pinned by SHA-256. Original and Generated paths are rebuilt
relative to that directory. No HTML, live DB, network, latest aliases or review
selections are used.

The six 256×128 clean pairs are PINK 1002, 1001, 1054 and GOLDEN 1088, 1087, 1119.
The historical means are 68.124% alpha IoU and 16.918% premultiplied RGBA MAE.
The absolute width errors in that order are 8, 15, 21, 8, 11 and 23 px.
Their median is 13 px. These are baseline values only.

The control requires the archived Arial Bold fingerprint and reproduces decoded
RGBA pixels for each clean pair before scoring alternatives. A replacement font
cannot establish baseline reproduction. If the original location is unavailable,
the configured font or the portable resolver must supply the exact control font.

## Fixed choices

The grid takes the first three distinct compatible faces from the archived font,
Nunito Bold, Nunito Sans 10pt Bold and Segoe UI Bold beside it, then the portable
resolver. `--font` overrides `sources.font_path`. An explicit override restricts
the experimental grid to that font. Invalid overrides fail explicitly. Require
upright non-condensed Bold with macrons. Name glyphs must be present, and VA text
uses the existing glyph fallback helper for symbols such as the dots in M・A・O.

| Group | Native-pixel presets |
|---|---|
| Natural width multiplier, side margin, top | (1.00, 4, 2), (0.95, 3, 1.5), (0.92, 2, 1) |
| Name stroke, gray shadow blur, opacity | (3.5, 1.3, 0.65), (4, 1.7, 0.75) |
| VA top, capsule padding, opacity out of 255 | (84, 5, 165), (85, 6, 180) |
| Palette | Existing gradient stops or earlier transitions anchored to cap height |

Ink is centered after horizontal fitting. The VA cap target is 20 px. Descenders
can push the VA down to maintain separation. A profile that cannot fit is rejected.
The grid exhausts at 24 profiles per font, at most 72 profiles and 438 clean
renders including the six controls. No reference-specific parameters are fitted.

The experimental profile records the selected font and SHA-256. With a missing or
changed binding, the Name resolver falls back to Round 6A using the portable font,
or honors an explicit different font with Round 6A. The modes `FALLBACK_ROUND6A`
and `OVERRIDE_ROUND6A` cannot count as calibrated evidence.

## Evaluation

Both images pass through the same flattened RGBA measurement functions. IoU uses
alpha ≥128. MAE averages all four premultiplied channels across the canvas.
The score is `0.5 × (MAE / 100 + 1 − IoU / 100)` using unrounded percentages.
The selector averages scores per character, then gives each character equal weight.
Ties use lower worst-character mean and then the profile fingerprint.

Width is the inclusive horizontal extent of alpha ≥220 on rows 0–78. Name top
uses the same mask. VA top uses rows 79–127 with alpha ≥235 and all RGB channels
≥236. Geometry errors are absolute differences. Clean reporting uses ordinary
pair means and six-pair medians. Missing foreground, clipped solid bounds or
no clear row between lines invalidate a trial.

Four selections each omit one character and all its palette variants. The
selector only receives training rows. The full selection uses all six clean
pairs independently. Both sets of decisions are locked before validation.
Held-out loss averages the four character means equally. These are checks on
a fixed grid designed after viewing the examples. They cannot establish
generalization alone.

Before selection, the archive inventory records skipped rows, excluded IDs,
incompatible metadata, corrupt images, conflicting labels for the same reference
hash, repeated clean names, voices and hashes, and duplicate hashes. The lowest
eligible ID represents each remaining hash. Only the locked winner is compared
with archived controls on this independent set. The archive is repository Global
fallback and may contain edits. Never use its results to select a runner-up or tune
presets. Reusing the same archive after tuning against its results is exploratory.

## Review and decision

Each session lives in `<name work dir>/reports/Calibration/<fingerprint>/`.
Repeating the command with unchanged inputs reuses completed per-pair records
and checks rendered PNG hashes. Changed code, fonts, inventory or environment
produce a separate directory. Changes to frozen decisions are rejected.

- `session.json` and `eligibility.csv` record profiles, provenance and exclusions.
- `scores.csv` contains per-pair results and rejection reasons. Profile directories
  hold PNGs and their cached measurement records.
- `selection.json`, `regression.csv` and `report.json` contain locked decisions,
  fold results and grouped comparisons. Regression and sheets require a valid winner.
- `review-1x.png` and `review-4x.png` show the six rows in the order above.
  Columns show Global, Round 6A, candidate, absolute alpha difference and solid
  contours. Red marks reference edges, cyan marks candidate edges, white marks both.
- `diagnostics.json` reports high-alpha occupancy, nearby translucent neutral
  shadow samples, VA alpha projections and eight normalized height bins of
  median RGB in the darkest and lightest quartiles of eroded opaque interiors.
  These are visual proxies. Sparse samples are null and ambiguous line separation
  is marked unavailable. Inspect lettering, gradient transitions, outline, shadow
  and capsule continuity visually.
- `verdict.md` summarizes the decision. Exit 0 means pending visual review,
  1 indicates failed gates, and 2 indicates an input or execution error.

Require clean mean IoU ≥80%, MAE ≤12%, median width error ≤5 px and both median
vertical errors ≤2 px. Both palettes must improve both means. No clean pair may
lose more than two IoU points or gain more than one MAE point. Held-out loss must
decrease. Require both palettes and both dimensions in regression, with neither
mean deteriorating in any group. Missing glyphs, invalid outputs, clipping and
collisions block adoption. The experiment never relaxes gates or changes defaults.

Separate numerical and visual review and explicit approval are required before
any production activation. Keep all local assets and generated reports out of Git.
