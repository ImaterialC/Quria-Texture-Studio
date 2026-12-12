---
trigger: always_on
description: Quria PR-only workflow, automated post-merge x.y.z (z+1) versioning lock, and core safety invariants.
---

- Never edit `src/quria/version.py` or `.github/version-bumps.log` during normal feature, fix, chore, or docs PRs; patch versions (`z+1`) are incremented automatically by `.github/workflows/version-bump-after-merge.yml` after each merged PR to `main`.
- Always work on a dedicated branch from `origin/main` and push without merging into `main` until explicitly instructed.
- Preserve `Global/` (read-only during `run`, add-only during `promote`) and `Manual/` (strictly read-only across all operations), raw Cygames JP CDN `master.db` defensive schema probing, and the unmapped-CJK guardrail.
- Keep core + CLI free of Qt dependencies (`Pillow` + stdlib only; `PySide6` stays optional under `[gui]`).
- Write any persistent plans or audit reports under `docs/reports/` and never commit `_work/` or local `config.json`.
