# Quria: PriconneRe:TL Texture Studio — by Cornelia — Name Coverage Report

- Generated: `2026-12-13 19:24:37 UTC`
- Mode: `STAGE-EXACT` (Active EN folders `Global/`, `Manual/`, `Re_Color/`, `Re_Image/` untouched during `run`)
- Detected DB Schema: `MODIFIED_EN_JP`
- Pillow available: `True`
- Total JP datamined textures scanned: **352**
- Active EN already installed: **351**
- Reference provenance: **ACTIVE_EN, REPO_GLOBAL_FALLBACK**
- Recolor 2D `(V, S)` LUT (`20x16`): **18/18** pixel-aligned `Global/` pairs (populated bins: P->G `110`, G->P `203`)
- Canvas padding (`256x128 -> 512x128` at `(128, 0)`): **0** total (0 same-style in `Staged_Exact_Match/`, 0 recolored in `Needs_Review_Recolored/`)
- Draft renderer: **0** rendered into `reports/Draft_Rendered/` (excluded IDs: `1185`; font: `arialbd.ttf`)
- Unmapped JP guardrail hits: **0** (see `unmapped_names.csv`)

## Triage Summary

| Bucket | Count | Action / Destination |
|---|---:|---|
| `EXISTING` | 351 | Preserved untouched in active EN Name tree |
| `EXACT_MATCH` | 0 | Staged in `Staged_Exact_Match/<Character>/` (0 written; 0 padded) -> promote add-only to `Global/` |
| `NEEDS_RECOLOR` | 0 | 2D LUT recolor in `Needs_Review_Recolored/<Character>/` (0 generated; 0 padded) -> promote to `Re_Color/` |
| `MISSING_MASTER` | 1 | Copied to `reports/Missing_Masters/` (1) & drafts in `reports/Draft_Rendered/` (0) -> promote to `Re_Image/` |
| `SPECIAL_STYLE_REVIEW` | 0 | Logged in `special_style_review.csv` (0 unmapped JP) |

## Notes

- Release-excluded dir parity: **0** datamined IDs exist only in excluded folders.
- Calibrated HSV centers: PINK=(334.2 deg, S=0.47, V=0.86); GOLDEN=(39.4 deg, S=0.63, V=0.75).

## unit_profile Cross-Check Mismatches

- Texture `1118` (unit `111801`): `unit_data` = `Pecorine (New Year)` / `ペコリーヌ（ニューイヤー）`; `unit_profile` = `ぺコリーヌ（ニューイヤー）` / `ぺコリーヌ（ニューイヤー）`
- Texture `1210` (unit `121001`): `unit_data` = `Pecorine (Overload)` / `ペコリーヌ（オーバーロード）`; `unit_profile` = `ぺコリーヌ（オーバーロード）` / `ぺコリーヌ（オーバーロード）`
- Texture `1804` (unit `180401`): `unit_data` = `Pecorine (Princess)` / `ペコリーヌ（プリンセス）`; `unit_profile` = `ぺコリーヌ（プリンセス）` / `ぺコリーヌ（プリンセス）`
- Texture `4271` (unit `427101`): `unit_data` = `ドクロ親父（サマー）` / `ドクロ親父（サマー）`; `unit_profile` = `ドクロ親父` / `ドクロ親父`
