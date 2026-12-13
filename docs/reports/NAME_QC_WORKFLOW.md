# Name Quality Control — repeatable renderer benchmark

## Purpose

QC deliberately generates a fresh artificial **Name + VA** for every selected original Global texture ID. It is independent of normal Name Pipeline classification and promotion. Existing, exact-match and recolor assets are NOT reused as generated output. The same production `render_draft_png()` function is invoked at the original dimensions with resolved English name, VA and DB target style.

Use **Name → Run Quality Control (QC)** in the main pipeline toolbar to generate all Global references immediately. Alternatively open **Quality Control (QC)**, optionally enter comma-separated IDs, then click **Generate / Regenerate QC + HTML**. Select a row for the side-by-side preview or **Open QC HTML** for the batch report. No Run Pipeline is required. After changing the renderer, restart Quria if the source code changed and run QC again. **QC History** opens the saved runs directory.

```sh
quria qc --config config.json --offline
quria qc --config config.json --ids 1070 --offline
```

## Reference truth

Prefer `sources.global_datamine_root` (e.g. the original Global `en_texture/unit` directory). If it has no Name textures, fall back to repository Global, then legacy Crunchyroll if Global is empty. The fallback is clearly labelled and may contain edited files. No per-ID mixing of sources. Neither JP textures nor a prior pipeline manifest is required.

QC uses the normal DB target style, which may differ from the observed original palette; this is reported explicitly. Unmapped name/VA, missing metadata, unsupported style and excluded IDs are shown as skipped without a generated PNG.

## Evidence and repeatability

```text
<work_dir>/reports/QC/
  qc.html                    # Latest comparison
  qc_manifest.csv            # Latest metrics, paths and hashes
  selections.csv             # Optional non-destructive proposals
  runs/<unique-UTC-run-id>/
    Original/                # Byte-for-byte snapshots
    Generated/               # Fresh renderer output
    qc.html                  # Archived side-by-side comparison
    qc_manifest.csv          # Archived per-ID metrics and SHA-256
    run.json                 # Renderer, font, database and input fingerprints
```

Each completed run has distinct paths and does not overwrite previous runs. HTML embeds PNGs by default; relative mode references archived snapshots and generated files. Compare the same texture IDs with matching reference hashes across rounds. The reports measure alpha IoU (threshold 128), full-canvas premultiplied RGBA mean absolute error and alpha bounds. These are reproducible numerical differences, **not** proof of artistic quality. Inspect typography, gradient, stroke, glow and VA placement visually.

No QC action deletes or overwrites active or original assets. Review selections are proposals only, not promotions; browser CSV exports are not automatically imported.

## Verification

Run `pytest -v` and the PySide6 offscreen GUI smoke test. Tests cover the direct toolbar action, independent generation, repeat-run evidence, original hashes, reference fallback and CLI access.
