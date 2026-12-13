# Name QC — Official vs Quria (initial implementation)

Baseline: `main@610c6ff32d234b3f6b7f66e142d7b18af43d8500`. This is a **new independent review workflow**, not a change to the normal Name triage or promotion policy.

## Why this exists

Normal `NameTextureModule.run()` classifies a texture ID already present in the active EN tree as `EXISTING` and immediately skips draft generation. Therefore its existing `gallery.html` cannot provide a same-ID official-to-renderer comparison for calibration. The initial texture samples supplied by the requester (`1182` generated, `1070` official) are **different characters**, so visual similarity alone cannot establish correctness or a calibrated per-character match.

## How to use

From the GUI: select **Name** mode, choose the **QC · Official vs Quria** tab, optionally enter comma-separated texture IDs, and click **Generate QC + HTML**. Select a result for checkerboard side-by-side preview. Click **Keep Official** or **Propose Quria Replacement** to record a local non-destructive review decision.

From the CLI:

```sh
quria qc --config config.json --ids 1070,1182 --offline
# Omit --ids to compare every Global/Crunchyroll Name asset.
# Add --no-embed-images for relative HTML (not portable).
```

The output is `<work_dir>/reports/QC/`:

- `Rendered/chara_name_<id>.png`: newly rendered candidates, never active assets.
- `qc_manifest.csv`: source and candidate paths, dimensions, names, VAs, statuses, review selections.
- `qc.html`: same-ID side-by-side cards, search/filter, standalone Base64 PNGs by default, and a browser-generated selections CSV.
- `selections.csv`: GUI review decisions. Preserved across QC regeneration. Browser-downloaded CSV is a **separate proposed-review export** and is not automatically imported into the app.

Unmapped or invalid identity, untranslated/missing VA, unsupported style, excluded draft IDs, and missing DB records are explicitly skipped. No guesses are rendered.

## Safety boundaries

QC reads official `Global/` and legacy `Crunchyroll/` references only, runs the shared Name and VA resolvers, then calls the existing Pillow `render_draft_png()`. It does **not** delete, overwrite, promote, or automatically switch priorities in the active EN tree. `Manual/` assets are excluded from the reference set. Existing normal `run`, `validate`, `preview`, and `promote` semantics stay unchanged. Deliberate replacement of official assets requires a separately approved migration contract and explicit review to reconcile protected provenance and the active-ID uniqueness validator.

## Visual calibration follow-up

The current QC renderer uses existing Round 6A typography defaults, not optimized measurements from a matched official/renderer pair. To close the visual gap, use the QC HTML to identify comparable IDs and measure name glyph proportions, cap-height, kerning, stroke/glow radius, VA baseline, gradient stops, alpha contours, and content bounds. Add settings/presets only after representative samples pass visual tests across short/long names, duo and collaboration tags, both palette styles and 256x128/512x128 sizes.

## Verification

```sh
python -m compileall -q src/quria tests
pytest -v
QT_QPA_PLATFORM=offscreen PYTHONPATH=src python -m unittest discover -s tests -v
```

This change adds `tests/test_name_qc.py` for candidate generation, portable HTML, proposal persistence, immutable reference hashes, Manual exclusion and CLI smoke.
