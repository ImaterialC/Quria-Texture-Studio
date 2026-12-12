# Changelog

All notable changes to **Quria: PriconneRe:TL Texture Studio** (authored by **Cornelia**) are documented in this file.

Patch versions (`x.y.z`, `z+1`) are incremented automatically once after each merged PR to `main` and logged in `.github/version-bumps.log`.

## [Unreleased]

### Added
- Canonical Single-Source-of-Truth version module (`src/quria/version.py`) with strict `x.y.z` validation and `bump_patch()`, wired dynamically to `pyproject.toml` and `quria.__version__`.
- Automated post-merge patch version bump workflow (`.github/workflows/version-bump-after-merge.yml`), stdlib bump helper (`.github/scripts/bump_version.py`), and immutable audit ledger (`.github/version-bumps.log`).
- Version identity stamping (`v<x.y.z>`) in `gallery.html` generator metadata, hero subtitle, and footer.
- Contributor and agent governance rules (`AGENTS.md`, `.agents/rules/quria-workflow.md`), `CHANGELOG.md`, and offline regression tests (`tests/test_versioning_and_governance.py`).

## [0.1.0] - 2026-12-12

### Added
- Initial standalone bootstrap (`8bfba16`) of **Quria: PriconneRe:TL Texture Studio** migrated from `ImaterialC/PriconneRe-TL` Round 6A (`f4c905e`).
- Shared modular core (`src/quria/core/`): movable `config.json` + preflight diagnostics, HTTP(S) CDN cache fetcher, defensive read-only SQLite loader supporting both modified DBs and raw Cygames JP CDN `master.db`, 4-stage JP→EN name resolver with unmapped-CJK guardrail, `Global/` & `Manual/` write guards, 2D `(V, S)` HSV LUT recolor & canvas padding engine, Round 6A 2× Pillow typography renderer, portable Base64 HTML gallery + contact sheets, fail-fast QA validator, and `TextureModule` plugin registry.
- Active `Name` module (`src/quria/modules/name/`) with pure 4-folder provenance (`Global/`, `Manual/`, `Re_Color/`, `Re_Image/`) and ready `Serif` plugin scaffold (`src/quria/modules/serif/`).
- Dual interface: zero-Qt headless CLI (`quria`) and dark-slate + gold/pink PySide6 desktop studio (`quria-gui`, `launch_quria.bat`).
