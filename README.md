## AI Code Audit — Start Here (ai-code-slices/00_MAP.md)
**STOP before reading large source files or scanning the full tree.** Pre-built symbol jump-maps and byte-exact slices for this repository are indexed in [`ai-code-slices/00_MAP.md`](ai-code-slices/00_MAP.md).

- **Step 1:** Open [`ai-code-slices/00_MAP.md`](ai-code-slices/00_MAP.md) first for the file inventory, split monolith folders, and unsplit symbol index.
- **Chat / MCP / Bounded-fetch AI:** Follow `00_MAP.md` → `<folder>/index.md` → read ONLY the targeted `.txt` slices (2 hops max; do not fetch monoliths whole).
- **Shell / Local-clone AI:** Use `<folder>/index.md` and the unsplit symbol index as your symbol-to-`Orig Lines` jump table, then read exact line ranges from canonical files (skip `.txt` mirrors and exclude `ai-code-slices/` from grep).
- **Audit rules:** Always cite **original repository line numbers** (`Orig Lines`), never slice-local line `1`. Canonical source files are authoritative; inspect `docs/` and `tests/` directly when relevant.

# Quria: PriconneRe:TL Texture Studio

> **Authored by Cornelia** — Modular localization toolchain, QA validator, and PySide6 desktop studio for *Princess Connect! Re:Dive* (`ImaterialC/PriconneRe-TL`) alpha textures.

Quria generalizes and hardens the proven **Round 6A Name texture localization pipeline** from `ImaterialC/PriconneRe-TL` (`feat/name-texture-pipeline`) into a standalone, path-independent studio with native support for **raw Cygames JP CDN `master.db`**, pure 4-folder provenance (`Global/`, `Manual/`, `Re_Color/`, `Re_Image/`), unbreakable Base64 HTML review galleries, and a **`Serif`** pipeline for catchphrase textures.

---


## Caravan buddy names

Select **Caravan** in the GUI and use **Run Pipeline → Preview → Promote**. Quria reads `a/caravan/texture/buddy` from the local JP datamine and resolves each six-digit unit ID through the JP database and Quria name dictionaries. It stages `<name> appears!` banners and skips IDs already translated in `Texture/Caravan`, including files with hash suffixes.

From a configured CLI, review the generated gallery and explicitly select IDs to install.

```sh
quria run --module caravan
quria preview --module caravan
quria promote --module caravan --ids 101001
quria promote --module caravan --ids 101001 --apply
```

Only the last command writes into `Other/Alpha/Caravan`. Promotion checks the manual folder again and preserves existing files. Select a local JP database or font with the Caravan GUI fields or with `--caravan-db` and `--caravan-font`.

## Key Features

- **Native Raw Cygames JP CDN `master.db` Support:**
  - Defensively probes `PRAGMA table_info(unit_data)` and `PRAGMA table_info(unit_profile)` for every optional column (`unit_name_jp`, `original_unit_id`, `kana`, `voice`, `catch_copy`), supporting both modified EN/JP reference DBs and raw JP-only Cygames CDN SQLite DBs without `OperationalError`.
  - Strictly read-only SQLite access (`mode=ro&immutable=1`) — never creates `-wal` or `-shm` sidecars.
  - Deterministic **4-stage JP→EN name resolver**:
    1. `name_overrides.json` (locked fan-TL spellings: `ルルィ→Lului`, `クリア→Quria`, `ホウオウ→Ho-oh`, `ルイズマリー→Louise Marie`, `キョウカ→Kyouka`, `ミソギ＆ミミ＆キョウカ→Misogi & Mimi & Kyouka`, `ネフィ＝ネラ→Nephi Nela`)
    2. Configurable `1_Names.txt` (`PriconneRe-TL` character & suffix dictionary)
    3. Optional `unit_names.txt` fallback
    4. **Unmapped CJK Guardrail:** Never silently renders raw Katakana/Kanji onto an English nameplate — flags unmapped units clearly in `unmapped_names.csv`, CLI warnings, `gallery.html`, and the GUI quick-override modal.
- **Round 6A Visual & QA Guarantees Preserved:**
  - Non-condensed Bold typography (`DejaVuSans-Bold` / `Arial Bold`) with 2× supersampling, ~52 px Line 1 cap height, ~20 px Line 2 `VA:` pure white fill, and wide edge-feathered luminous white cloud halo.
  - Empirically sampled official Crunchyroll `GOLDEN` & `PINK` vertical fill/stroke gradient palettes.
  - Pixel-aligned 2D `(V, S)` HSV LUT Pink ↔ Golden recoloring preserving alpha and neutral drop shadows, plus zero-resampling `256×128 → 512×128` canvas padding at offset `(128, 0)`.
  - Homonym-only `(GuP)` on `1393 Maho` (stripped on non-colliding `1392 Miho` & `1394 Erika`), data-driven duo detection (`&`/`＆`), macron VA standard (`Ō/ō/Ū/ū`), `M・A・O` protection, `1185` Karin hard exclusion, and structural VA-parity checks.
- **Pure 4-Folder Provenance & Protected-Folder Guards:**
  - Automated `run` **never mutates** `Global/`, `Manual/`, `Re_Color/`, or `Re_Image/` — exact clones and padded canvases stage safely into `work_dir/Staged_Exact_Match/`.
  - Explicit `promote --apply` routes:
    - `Staged_Exact_Match/` → `Global/<Character>/` in **strict add-only mode** (refuses to overwrite or delete existing files in `Global/`)
    - `Needs_Review_Recolored/` → `Re_Color/<Character>/` (+ VA-verified alt fan-out)
    - `reports/Draft_Rendered/` → `Re_Image/<Character>/` (+ VA-verified alt fan-out)
  - `Manual/` is **strictly read-only across all operations**.
- **Unbreakable Portable HTML Gallery:**
  - `--embed-images` (**ON by default**) embeds JP and EN PNGs directly as Base64 `data:image/png;base64,...` URIs inside `gallery.html` so moving, archiving, or sharing the HTML file never breaks images.
  - Optional `--no-embed-images` builds a lightweight relative-path gallery backed by `reports/jp_ref/`.
- **Dual Interface:** Dark-slate + Gold/Pink **PySide6 Desktop Studio GUI** AND a zero-Qt **Headless CLI** (`init-config`, `run`, `preview`, `validate`, `promote`, `gui`).

---

## Architecture

```text
Quria-Texture-Studio/
├── pyproject.toml                   # Package metadata, `quria` & `quria-gui` entry points
├── config.example.json              # Movable paths & CDN configuration template
├── launch_quria.bat                 # One-click Windows GUI launcher
├── run_quria_cli.bat                # Windows CLI wrapper
├── src/quria/
│   ├── defaults/                    # Packaged default config & locked name_overrides.json
│   ├── core/                        # Shared infrastructure (reused across all texture modules)
│   │   ├── config.py                # Movable config.json schema & preflight diagnostics
│   │   ├── fetcher.py               # Local / HTTP(S) CDN fetcher with ETag/SHA-256 disk cache
│   │   ├── database.py              # Defensive PRAGMA table_info RO SQLite loader
│   │   ├── name_resolver.py         # 4-stage JP->EN resolver + unmapped guardrail + VA map
│   │   ├── guards.py                # ProtectedFolderGuard (Global/ & Manual/ barriers)
│   │   ├── recolor.py               # 2D (V, S) HSV LUT engine & transparent canvas padding
│   │   ├── typography.py            # Round 6A 2x Pillow renderer & luminous cloud halo
│   │   ├── gallery.py               # Base64 portable HTML gallery & PNG contact sheets
│   │   ├── validator.py             # Fail-fast QA validator
│   │   └── plugin.py                # TextureModule ABC & ModuleRegistry
│   ├── modules/
│   │   ├── name/                    # Active Name (chara_name_*.png) module
│   │   └── serif/                   # Serif catchphrases and ascension variants
│   ├── cli/                         # Headless CLI subcommands + shared CLI builder
│   └── gui/                         # PySide6 dark-slate + gold/pink desktop studio
└── tests/                           # 100% offline unit tests (modified DB, raw JP DB, GUI smoke)
```

---

## Movable Folder Map

All paths live in `config.json` (zero hardcoded paths or CDN URLs in code).

| Folder | Role | Mutability Policy |
|---|---|---|
| `<active_en_dir>/Global/` | Official Global assets + promoted exact clones | **Read-only during `run`** • **Strict Add-Only during `promote`** |
| `<active_en_dir>/Manual/` | Hand-crafted custom textures | **Strictly Read-Only across ALL operations** |
| `<active_en_dir>/Re_Color/` | Promoted 2D LUT Pink ↔ Golden recolors | Written only on explicit `promote --apply` |
| `<active_en_dir>/Re_Image/` | Promoted Round 6A rendered drafts | Written only on explicit `promote --apply` |
| `<work_dir>/Staged_Exact_Match/` | Staged exact & padded clones awaiting promotion | Regenerated cleanly on `run --apply` |
| `<work_dir>/Needs_Review_Recolored/` | Staged 2D LUT recolors awaiting review | Regenerated cleanly on `run --recolor` |
| `<work_dir>/reports/Draft_Rendered/` | Staged Round 6A two-line drafts (excl. `1185`) | Regenerated cleanly on `run --render-drafts` |
| `<work_dir>/reports/gallery.html` | Self-contained Base64 HTML review gallery | Rebuilt via `run` or `preview` |
| `<work_dir>/reports/unmapped_names.csv` | Unmapped JP guardrail worklist | Rebuilt on every `run` |

---

## Configuration (`config.json`)

Generate a starter config and default `name_overrides.json` in your working directory:

```bash
quria init-config --output config.json
```

Each entry in `sources` accepts a local file/folder path, an optional `cdn_url` (supporting direct HTTP(S) downloads, `.gz` compressed DBs, or `.zip` texture packs cached under `work_dir/cache/`), and a `prefer` policy (`local_then_cdn`, `cdn_then_local`, `local_only`, `cdn_only`):

```json
{
  "schema_version": 1,
  "active_module": "name",
  "sources": {
    "master_db": { "local_path": "D:/Kyouka-Reference/sample/master.db", "cdn_url": "", "prefer": "local_then_cdn" },
    "jp_textures": { "local_path": "D:/CDN", "cdn_url": "", "prefer": "local_then_cdn" },
    "name_dictionary": { "local_path": "D:/PriconneRe-TL/src/BepInEx/Translation/en/Text/Character/1_Names.txt", "cdn_url": "", "prefer": "local_then_cdn" },
    "va_dictionary": { "local_path": "D:/PriconneRe-TL/src/BepInEx/Translation/en/Text/Character/2_Voice Actress.txt", "cdn_url": "", "prefer": "local_then_cdn" },
    "unit_names_fallback": { "local_path": "D:/PriconneRe-TL/src/BepInEx/Translation/en/Other/unit_names.txt", "cdn_url": "", "prefer": "local_then_cdn" },
    "name_overrides": "name_overrides.json",
    "font_path": ""
  },
  "outputs": {
    "active_en_dir": "D:/PriconneRe-TL",
    "global_subdir": "Global",
    "recolor_subdir": "Re_Color",
    "reimage_subdir": "Re_Image",
    "manual_subdir": "Manual",
    "work_dir": "_work/quria_name"
  },
  "options": {
    "pad_canvas": true,
    "strict_palette": false,
    "include_excluded_dirs": false,
    "embed_gallery_images": true,
    "excluded_draft_ids": [1185],
    "excluded_release_dirs": ["New folder", "[Dump]", "Template"]
  }
}
```

Set the **Datamine root (JP)** and **Translation repository root** once. Switching between Name and Serif resolves the module's paths automatically:

| Mode | JP (standard CDN layout) | EN (relative to repository root) | Default work path |
|---|---|---|---|
| Name | `a/unit/name` | `src/BepInEx/Translation/en/Other/Alpha/Name` | `_work/quria_name` |
| Serif | `a/unit/serif` | `src/BepInEx/Translation/en/Other/Alpha/Serif` | `_work/quria_serif` |

The existing config keys remain compatible: `sources.jp_textures.local_path` and `outputs.active_en_dir` now accept the shared roots. Canonical legacy leaf paths are normalized in memory on load; the JSON file changes only when explicitly saved. Standalone module folders and custom datamine roots remain supported; when the standard CDN layout is absent, the module uses filename-filtered discovery. Missing canonical module folders are reported rather than silently falling back to the other module.

If any folder is moved or deleted later, Quria's preflight check highlights the exact missing path in CLI and GUI without crashing.

---

## Installation

### Headless CLI Only (Minimal Dependencies — Ideal for CI)
```bash
pip install -e .
# or: pip install -r requirements.txt
```

### Desktop GUI + CLI (Windows / macOS / Linux)
```bash
pip install -e ".[gui]"
# or: pip install -r requirements-gui.txt
```

---

## Desktop GUI Walkthrough

Launch the dark-slate + gold/pink studio by double-clicking **`launch_quria.bat`** or running:

```bash
quria gui --config config.json
```

1. **Header & Mode Switcher:** Switch between **Name (Active)** and **Serif (Active)**, monitor the live **Preflight Status Pill**, and open/save/initialize `config.json`.
2. **Left Sources & Protected Folders Drawer:** Pick local files/folders or paste CDN URLs; live status dots indicate `OK`, `CDN_READY`, `WARNING`, or `MISSING`. Protected lock badges confirm `🔒 Global/` and `🔒 Manual/` invariants at a glance.
3. **Triage Badges & Filterable Table:** Click summary chips (`All`, `Exact Match`, `Needs Recolor`, `Drafts`, `Missing Master`, `Unmapped JP`, `Special Review`, `Existing`) or search by ID, EN/JP name, VA, or folder.
4. **Live Side-by-Side Checkerboard Preview:** Inspect `JP Datamine` vs `EN Staged / Draft` with `Fit / 1x / 2x` zoom. Directly click **Approve → Global/ (Add-Only)**, **Approve → Re_Color/**, **Approve → Re_Image/**, or **Reject Staged File**.
5. **Unmapped JP Quick-Override:** When using a raw Cygames CDN `master.db`, select any `UNMAPPED_JP` row and click **Add JP → EN Override…** to save the English spelling straight into `name_overrides.json`.
6. **One-Click Exports & Live CLI Strip:** Export a self-contained Base64 HTML gallery (or rebuild lightweight relative HTML), and copy the live equivalent `quria run ...` command from the bottom strip at any time.
7. **Startup JP Check, Update & Corrupt-PNG Repair:** Configure **Kyouka • JP sources** in the left drawer (installation folder, Python launcher, and arguments). On startup, Quria runs a background check without blocking local work; **Check JP sources** re-runs it after settings edits. **Update JP sources** appears only when a Master DB update, missing bundles, or a confirmed corrupt canonical JP PNG is detected, and leaves **Run Pipeline** manual after syncing (clearing stale reviews and galleries). When a Name/Serif preview or QC snapshot fails to decode, Quria validates only the implicated canonical JP PNG and offers single-file repair on the next **Update JP sources**.

### GUI file handling and database selection

Kyouka installation-folder detection is passive: Quria offers a detected folder without launching it or changing the active configuration. Editing a source marks **Save config.json \*** until the user saves or reverts the change. When the configured Master DB differs from Kyouka's `master_cdb_derived.db`, the GUI shows both paths and offers **Switch to Kyouka DB**; the switch is explicit and refreshes the database-backed preview and overrides.

Source rows accept drops that match their file or folder type. Dropping a PNG locates its row, and dropping a preview back onto the table selects the exact source row even when filters hide it. Dragging a preview out is copy-only. Right-click a source or preview for **Show Location** and **Copy Path** (previews offer **Copy Image Path**); paths with spaces and Unicode are supported.

---

## Headless CLI Reference

```bash
# 1. Create starter config.json + name_overrides.json
quria init-config --output config.json

# 2. Dry-run audit + 2D LUT recolors + Round 6A drafts + portable Base64 gallery
quria run --config config.json --apply --recolor --render-drafts --embed-images

# 3. Rebuild portable Base64 HTML (default) or lightweight relative HTML + contact sheets
quria preview --config config.json --embed-images
quria preview --config config.json --no-embed-images

# 4. Run fail-fast QA validation suite
quria validate --config config.json

# 5. Promote approved staged assets into Global (add-only), Re_Color, and Re_Image
quria promote --config config.json --apply

# 6. Read-only JP sync check, then explicit JP sync via a local Kyouka installation
quria jp check --config config.json
quria jp check --config config.json --json
quria jp sync --config config.json
quria jp sync --config config.json --json
quria jp sync --config config.json --repair D:/CDN/a/unit/serif/chara_serif_100101_01.png
```

Every `config.json` path or URL can also be overridden directly via CLI flags (`--master-db`, `--jp-dir`, `--active-en-dir`, `--work-dir`, `--name-dict`, `--va-dict`, `--unit-names`, `--name-overrides`, `--font`, `--offline`).

---

## JP sync check (`quria jp check`)

`quria jp check` is a **read-only** diagnostic that asks a local [Kyouka Asset Explorer](https://github.com/ImaterialC/Kyouka-Asset-Explorer-Beta) installation whether the JP Master DB is current and whether the local JP texture datamine covers every `unit_chara_name_*` / `unit_chara_serif_*` bundle of the installed TruthVersion. It never writes to the database, the Kyouka config, or the texture folders.

Configuration (`config.json`):

```json
{
  "kyouka_sync": {
    "root": "D:/Kyouka-Asset-Explorer-Beta",
    "python": "py",
    "python_args": ["-3.12"]
  },
  "sources": {
    "master_db": { "local_path": "D:/Kyouka-Asset-Explorer-Beta/master_cdb_derived.db", "prefer": "local_only" },
    "jp_textures": { "local_path": "D:/CDN", "prefer": "local_only" }
  }
}
```

- `kyouka_sync.root` must point at the Kyouka installation containing `kyouka_asset_explorer.py`; `python` + `python_args` form the launcher (default `py -3.12`).
- `sources.master_db.local_path` must resolve to the **same** database file Kyouka reports (e.g. `master_cdb_derived.db`), and `sources.jp_textures.local_path` must be a local datamine root — CDN fallbacks cannot be verified locally.
- Requires Kyouka **1.0.148+**. A pinned `kyouka_config.json` `"version"` marks the result `pinned` and skips the remote TruthVersion.

Output: text mode prints `Master DB:`, installed/remote TruthVersions, `JP texture coverage:` (`complete`, `missing`, `unverified`, `unknown`), per-family missing bundle lists, unresolved bundles, and warnings on stderr. `--json` emits one `schema_version: 1` object with `db_status`, `active_version`, `remote_version`, `kyouka_version`, `coverage`, `missing`, `unresolved`, and `warnings`.

Only **confirmed** gaps are reported as `missing`; duplicate, malformed, or ambiguous bundle names are listed under `unresolved` and yield `unverified` instead. Coverage is filename-presence only — undecodable PNGs still count as present.

Exit codes:

| Code | Meaning |
|---|---|
| `0` | Check completed and the remote TruthVersion is known (coverage may still be `missing` or `unverified`). |
| `1` | Coverage is `unknown` or no remote version could be established (fresh offline run, pinned Kyouka, missing config/DB, Kyouka errors). |

A complete inventory fetched while online is reused **only** within the same `JPChecker` instance, for the same Kyouka root and TruthVersion; a fresh offline CLI run reports `unknown` coverage.

## JP sync (`quria jp sync`)

`quria jp sync` is the **write** counterpart of `jp check`. It verifies the same preconditions (shared canonical JP root, compatible read-only Kyouka settings, unpinned config, confirmed online DB check), updates the Master DB through Kyouka when `update_available`, inventories the active TruthVersion, and downloads **only** the missing `unit_chara_name_*` / `unit_chara_serif_*` bundles as PNGs into the canonical `a/unit/name` / `a/unit/serif` layout. It is idempotent: a second run with full coverage does nothing. Close other Kyouka writers before syncing; OS locks reject concurrent Quria syncs and block DB replacement while Name/Serif readers are active.

`--repair PNG` (repeatable) validates an existing canonical JP PNG and replaces it **only** when it is corrupt, extracting a clean sibling copy to a temporary directory first and swapping it in atomically. Healthy files, files outside the active inventory, and paths outside the JP root are rejected or left untouched. Without `--repair`, present-but-corrupt PNGs still count as coverage and are never replaced.

Sync output adds `status` (`ok`, `partial`, `error`, `cancelled`), `added`, `repaired`, and `failed` (bundle → sanitized reason) to the `jp check` fields; `--json` emits the same single `schema_version: 1` object.

Exit codes:

| Code | Meaning |
|---|---|
| `0` | Sync completed with no failed or missing bundles (`status: ok`). |
| `1` | `status` is `partial` or `error` (failed bundles, unresolved precondition, Kyouka/DB problems). |
| `130` | Cancelled (`status: cancelled`); re-run `jp sync` to resume — already-written PNGs are kept. |

Interrupted extractions can leave valid PNGs behind; the next run treats them as present and only fetches the remaining gaps.

---

## Serif review and export

Use the same JP and translation roots as Name. The Serif Pipeline tab and CLI write to the separate Serif work directory. The optional external Global root accepts `serif/` or `a/unit/serif/`. In `auto`, configuring that root enables reference mode. Use `--reference-mode incremental` to check installed assets first.

```bash
quria run --config config.json --module serif --offline
quria validate --config config.json --module serif --offline
quria preview --config config.json --module serif --embed-images --offline
quria promote --config config.json --module serif --offline
```

The last command previews additions. Review the gallery and staged files before adding `--apply` to **promote**. Lossless copies, padding and transparent trims go to `Global/` in add-only mode. Reviewed two-line unwraps, isolated edge cleanup, horizontally squeezed PNGs and single-line drafts go to `Re_Image/`. Existing organized variants block automatic additions. Runs preserve the original files.

See the [Serif dimension audit and review guide](docs/reports/SERIF_DIMENSION_AUDIT.md) for the size matrix, staging rules and translation workflow.

### Local Serif OCR and GitHub MCP translation

Run the Serif pipeline first to create its manifest, then transcribe missing Japanese text with the optional local Manga OCR interpreter:

```bash
quria run --config config.json --module serif --offline
quria serif ocr --config config.json
quria serif ocr --config config.json --ids 142001 --json
```

Set `ocr.python` and optional `ocr.python_args` in `config.json` to select a local OCR environment. OCR updates only eligible Serif dictionary rows, skips rows that already have Japanese or English, and is a no-op on a repeated run. In the GUI, **Run Local OCR** transcribes missing rows; **OCR This Image** previews one image, and saving its text requires an explicit editor action.

For translation, `tl-export` creates an inline CSV and GitHub MCP prompt by default. `--push` uploads the batch when a local GitHub credential is available and returns a commit-pinned input URL; credentials are not stored in `config.json`. `tl-check` previews new output batches without applying them. `tl-sync` is also preview-only unless `--apply` is passed; use `--file` to import a local CSV, and add `--force` only when intentionally replacing existing English:

```bash
quria serif tl-export --config config.json
quria serif tl-export --config config.json --push
quria serif tl-check --config config.json
quria serif tl-sync --config config.json
quria serif tl-sync --config config.json --apply
quria serif tl-sync --config config.json --file translated.csv --apply
quria serif tl-sync --config config.json --file translated.csv --apply --force
```

The default `github_tl` settings target `ImaterialC/A` on `main` under `Quria/SerifTL`, with the glossary read from `ImaterialC/PriconneRe-TL`. Imports validate filenames and CSV rows, preserve existing dictionary columns and English unless explicitly forced, and report rejected rows instead of partially accepting invalid content.

---

## Running Offline Tests

```bash
# Headless core, DB, typography, gallery & CLI suite
pytest -v

# Full suite including offscreen PySide6 GUI smoke test
QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -v
```

---

*Built with care for the Princess Connect! Re:Dive translation community — **Quria: PriconneRe:TL Texture Studio** by **Cornelia**.*
