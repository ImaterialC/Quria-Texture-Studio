# Name: Global reference audit and incremental workflow

## Sources (read-only unless explicit promotion)

- JP datamine root: e.g. `D:/CDN`, resolved to the Name texture subtree.
- Original Global EN datamine: e.g. `C:/[Gacha]/PSD/Priconne/en_texture/unit`. If it contains a `name/` folder, use that folder. Standalone Name folders also work.
- Active translation repository: e.g. `C:/[Gacha]/PriconneRe-TL`, resolved to `src/BepInEx/Translation/en/Other/Alpha/Name`.

The external originals are the exclusive template inventory if any matching Name textures exist. If the external source is unset, missing or has no matching textures, use repository `Name/Global/` as the fallback, or legacy `Crunchyroll/` only if Global is empty. Fallback artwork may have been edited. Do not combine originals with fallback per ID. Manual, Re_Color and Re_Image are active outputs, not original templates.

## Classification modes

- **Auto (default):** reference audit if the external root is configured (including an empty directory); otherwise incremental.
- **Reference audit:** classify every JP ID against the reference inventory, regardless of whether the translation is already installed.
- **Incremental:** skip installed IDs as EXISTING, classify only missing ones.

| Recipe | Action |
| --- | --- |
| EXACT_MATCH | Use compatible character, VA, palette and dimensions; prefer same ID, otherwise compatible alternate; supported padding only |
| NEEDS_RECOLOR | Use a compatible opposite-color template and recolor |
| MISSING_MASTER | No compatible character master exists; optionally render Name + VA |
| NONE / skipped | Special style, unsafe metadata/dimensions, or audit-excluded ID; no automatic output |
| EXISTING | Incremental only: already installed |

The internal SPECIAL_STYLE_REVIEW bucket and diagnostic CSV are retained. Active EN presence and reference provenance are separate manifest fields. Audit candidates are staged outside the active repository. Existing active IDs cannot be promoted over or duplicated; audit promotion does not fan out to unreviewed IDs. QC uses the same external/fallback reference selection for same-ID comparison with fresh Quria rendering. QC does not require JP input.

CLI example: `quria run --config config.json --global-datamine-root "C:/[Gacha]/PSD/Priconne/en_texture/unit" --reference-mode auto --apply --recolor --render-drafts`.

This change implements original Global selection for Name only; Serif's renderer remains a separate implementation.
