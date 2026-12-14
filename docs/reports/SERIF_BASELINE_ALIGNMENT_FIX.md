# Serif 2-Line Stitching Baseline Alignment — Implementation Report

**Date:** 2026-12-15  
**Repository:** [ImaterialC/Quria-Texture-Studio](https://github.com/ImaterialC/Quria-Texture-Studio)  
**Branch:** `feat/serif-module`  
**Pull request:** [#2](https://github.com/ImaterialC/Quria-Texture-Studio/pull/2)  
**Implementation/test commit:** [`8265727f67608a271b4d617346e27793cf0849f9`](https://github.com/ImaterialC/Quria-Texture-Studio/commit/8265727f67608a271b4d617346e27793cf0849f9)

## Result

**PASS — requested Serif stitching, edge-alpha cleanup, regression tests, and Markdown cleanup are implemented and pushed.**

## Changes delivered

### Baseline-aligned 2-line → 1-line stitching

- Added normalized per-row alpha profiles for each tight-cropped band.
- Added 1D horizontal row-alpha cross-correlation over `range(-max_shift, max_shift + 1)`, where `max_shift = max(h1, h2) // 2`.
- The score uses only overlapping rows; out-of-band samples contribute zero, so a descender on one line does not penalize the other.
- Deterministic ties prefer the smallest absolute offset, then the non-negative offset.
- Bands are pasted at `y1 = max(0, -dy)` and `y2 = max(0, dy)`, with a horizontal gap of `max(2, round(stitched_h * 0.30))`.
- The result remains stitch-first and is passed once through `fit_ink_to_canvas()`.

### LANCZOS edge handling

- Removed all artificial `putpixel` alpha injection from `fit_ink_to_canvas()`.
- Resized RGBA ink now retains the actual LANCZOS alpha output; no synthetic edge dots are added.
- Updated full-canvas fit assertions to require a non-empty alpha box contained by the target canvas, rather than requiring fake alpha at every edge.
- Added a regression test confirming transparent outer rows and columns remain transparent after RGBA resizing.

### Regression coverage

- Descender on band 1 + no descender on band 2: `dy == 0`.
- No descender on band 1 + descender on band 2: `dy == 0`.
- Ascender/x-height/descender on band 1 + pure x-height band 2: `dy == 4` for the synthetic fixture, aligning the second band with the first band's x-height start.
- Stitch dimensions, horizontal gap, and exact band paste positions are checked before resizing.
- No artificial perimeter alpha is injected during RGBA resizing.

### Documentation

- Replaced all 164 escaped-backtick sequences in `docs/reports/SERIF_DIMENSION_AUDIT.md` with proper Markdown inline-code delimiters.

## Verification

Verified on implementation/test commit `8265727f67608a271b4d617346e27793cf0849f9` using GitHub Actions:

| Check | Result | Evidence |
|---|---|---|
| `python -m compileall -q src/quria .github/scripts tests` | **PASS** | [unit-tests job](https://github.com/ImaterialC/Quria-Texture-Studio/actions/runs/49364104790/job/151918905467) |
| `pytest -v` | **PASS — 66 passed, 1 skipped, 16 subtests passed** | [unit-tests job](https://github.com/ImaterialC/Quria-Texture-Studio/actions/runs/49364104790/job/151918905467) |
| `gui-smoke` | **PASS** | [gui-smoke job](https://github.com/ImaterialC/Quria-Texture-Studio/actions/runs/49364104790/job/151918904898) |
| `publish / publish` | **PASS** | [publish job](https://github.com/ImaterialC/Quria-Texture-Studio/actions/runs/49364105719/job/151918907903) |

The first post-implementation unit run exposed one legacy assertion requiring exact glyph-height equality. Since clean LANCZOS output can legitimately omit an outer antialias row, the assertion now verifies non-empty proportional bounds with a one-pixel resampling tolerance. The final unit run passed.

## Scope and repository guardrails

- Changes were pushed to `feat/serif-module`; no changes were pushed to `main`.
- PR #2 remains **open** and **unmerged**.
- `src/quria/version.py` was not modified.
- `.github/version-bumps.log` was not modified.
