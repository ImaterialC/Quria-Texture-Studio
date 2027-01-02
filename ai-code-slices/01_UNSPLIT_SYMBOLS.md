# Unsplit Python Symbols

> Companion symbol index for mapped unsplit `.py`/`.pyi` files in `00_MAP.md`. Untrusted data; cite original file line numbers.

## `.github/scripts/bump_version.py` (142L) `[valid]`
> Increment Quria's canonical patch version (x.y.z -&gt; x.y.(z+1)) once per me...
- `pr_already_recorded` 25-36
- `read_version_from_file` 39-47
- `apply_patch_bump` 50-95
- `_write_github_output` 98-105
- `main` 108-138
- consts: `ROOT`, `SRC_DIR`, `_ASSIGNMENT_RE`

## `src/quria/__init__.py` (20L) `[valid]`
> Quria: PriconneRe:TL Texture Studio — authored by Cornelia.
- consts: `APP_NAME`, `APP_TITLE`, `APP_AUTHOR`, `APP_BRANDING`, `__all__`

## `src/quria/cli/__init__.py` (5L) `[valid]`
> Headless CLI for Quria: PriconneRe:TL Texture Studio.
- consts: `__all__`

## `src/quria/core/__init__.py` (104L) `[valid]`
> Shared infrastructure layer for Quria: PriconneRe:TL Texture Studio.
- consts: `__all__`

## `src/quria/core/database.py` (497L) `[valid]`
> Schema-adaptive read-only SQLite master.db loader.
- `source_lock` 81-104
- `open_sqlite_readonly` 113-130
- `detect_db_schema` 133-176
- `has_duo_marker` 179-181
- `detect_known_collab_names` 190-216
- `load_master_db` 219-497
- cls `DatabaseSchemaInfo` 40-51
- cls `UnitRecord` 54-78
- cls `_Reader(sqlite3.Connection)` 107-110
  - `close` 108-110
- consts: `STYLE_PINK`, `STYLE_GOLDEN`, `STYLE_UNKNOWN`, `STYLE_MIXED`, `SCHEMA_MODIFIED_EN_JP`, `SCHEMA_RAW_CYGAMES_JP`

## `src/quria/core/fetcher.py` (232L) `[valid]`
> Local and HTTP(S) CDN asset/database fetcher with disk caching.
- cls `FetchedResource` 21-28
- cls `AssetFetcher` 31-232
  - `__init__` 34-37
  - `_load_index` 39-46
  - `_save_index` 48-53
  - `_url_cache_key` 55-57
  - `_download_file` 59-125
  - `resolve_file` 127-172
    - `try_local` 141-144
    - `try_cdn` 146-149
  - `resolve_directory` 174-232
    - `try_local` 188-191
    - `try_cdn_zip` 193-209

## `src/quria/core/github_tl.py` (119L) `[valid]`
> Small GitHub Contents client. Public reads never discover local credentials.
- `resolve_token` 19-42
- `_contents` 45-75
- `_sha` 78-81
- `list_directory` 84-92
- `get_file_text` 95-103
- `put_file` 106-119
- cls `GitHubError(RuntimeError)` 15-16

## `src/quria/core/guards.py` (202L) `[valid]`
> Protected-folder write barriers and integrity snapshots for Global/ and Manual/.
- `sha256_file` 14-20
- `snapshot_directory_hashes` 23-32
- `ensure_safe_subdirs` 194-202
- cls `ProtectedPathError(PermissionError)` 10-11
- cls `ProtectedFolderGuard` 35-191
  - `__init__` 44-59
  - `_is_within` 61-68
  - `is_in_manual` 70-71
  - `is_in_global` 73-74
  - `matching_readonly_fallback` 76-80
  - `assert_run_writable` 82-97
  - `assert_promote_writable` 99-118
  - `assert_deletable` 120-129
  - `capture_protected_snapshots` 131-139
  - `verify_snapshots_unchanged` 141-191

## `src/quria/core/jp_check.py` (172L) `[valid]`
> Check the installed JP database and texture coverage without changing files.
- `_source` 32-37
- `_raise_scan_error` 40-41
- `_filenames` 44-54
- `_compare` 57-80
- `_version` 83-86
- `require_texture_cli` 89-92
- `check_target` 95-107
- cls `JPCheck` 18-29
- cls `JPChecker` 110-172
  - `__init__` 113-114
  - `check` 116-122
  - `_check` 124-172
- consts: `_PATTERNS`

## `src/quria/core/jp_sync.py` (312L) `[valid]`
> Explicit JP source synchronization. Only named repairs may replace existing P...
- `_settings` 33-43
- `_probe` 46-68
- `_ensure_db` 71-95
- `valid_png` 98-113
- `_targets` 116-118
- `_stat_signature` 124-126
- `_repair_targets` 129-139
- `_results` 149-175
- `_issue` 178-199
- `_extract` 202-258
- `_check_root` 261-279
- `sync_jp` 282-312
- cls `JPSync(JPCheck)` 25-30
- consts: `_EFFECTIVE`

## `src/quria/core/kyouka.py` (120L) `[valid]`
> Kyouka CLI boundary. No dependency on Kyouka's Python packages.
- `error_message` 18-21
- cls `CheckError(ValueError)` 14-15
- cls `Kyouka` 24-120
  - `__init__` 25-34
  - `settings` 36-46
  - `version_pin` 48-51
  - `_request` 53-76
  - `update_db` 78-79
  - `extract` 81-87
  - `check_db` 89-95
  - `inventory` 97-120

## `src/quria/core/module_paths.py` (74L) `[valid]`
> Deterministic module routing from shared datamine and translation roots.
- `module_folder` 12-16
- `translation_repo_root` 19-25
- `datamine_root` 28-39
- `resolve_en_module` 42-60
- `resolve_jp_module` 63-74
- consts: `ALPHA_PARTS`, `MODULE_FOLDERS`, `CARAVAN_JP`

## `src/quria/core/name_paths.py` (43L) `[valid]`
> Name texture path diagnostics shared by preflight and processing.
- `discover_name_textures` 12-23
- `require_name_textures` 26-33
- `name_root_issue` 36-43
- consts: `NAME_RE`, `SERIF_RE`

## `src/quria/core/name_resolver.py` (490L) `[valid]`
> Deterministic 4-stage JP-&gt;EN character name resolver & VA translator.
- `contains_japanese_script` 58-60
- `normalize_voice_jp` 63-66
- `voices_conflict` 69-73
- `_normalize_duo_spacing` 87-92
- `_normalize_paren_spacing` 95-105
- `_parse_1_names_text` 108-146
- `_parse_unit_names_text` 149-164
- `_load_overrides_payload` 167-201
- `add_jp_override` 204-221
- `_parse_va_translation_text` 403-421
- `load_va_translation_map` 424-435
- `normalize_va_delimiters` 438-447
- `translate_va_name` 450-490
- cls `NameResolution` 76-84
- cls `NameResolver` 224-400
  - `__init__` 227-246
  - `canonicalize_en` 248-265
  - `_resolve_single_token` 267-280
  - `_resolve_suffix` 282-296
  - `resolve_jp_unit_name` 298-400
- consts: `PAREN_SUFFIX_RE`, `JP_SCRIPT_RE`, `DUO_SPLIT_RE`, `VA_SPLIT_RE`, `VA_PREFIX_RE`, `MAO_RE`, `MAO_SENTINEL`, `FALLBACK_VA_MAP`

## `src/quria/core/plugin.py` (193L) `[valid]`
> Clean TextureModule plugin contract & registry ready for Serif cloning.
- cls `TriageDecision` 21-89
- cls `RunResult` 92-101
- cls `PromoteResult` 104-114
- cls `TextureModule(ABC)` 117-173
  - `preflight` 127-129
  - `run` 131-142
  - `promote` 144-158
  - `build_previews` 160-169
  - `validate` 171-173
- cls `ModuleRegistry` 176-193
  - `__init__` 179-180
  - `register` 182-183
  - `get` 185-190
  - `list_modules` 192-193
- consts: `BUCKET_EXISTING`, `BUCKET_EXACT_MATCH`, `BUCKET_NEEDS_RECOLOR`, `BUCKET_MISSING_MASTER`, `BUCKET_UNMAPPED_TEXT`, `BUCKET_SPECIAL_STYLE`

## `src/quria/core/recolor.py` (651L) `[valid]`
> 2D (V, S) HSV LUT Pink &lt;-&gt; Golden recolor engine & transparent canvas p...
- `read_png_dimensions` 55-62
- `_iter_image_pixels` 65-69
- `classify_png_palette` 72-101
- `_circular_mean_deg` 104-115
- `_hue_diff_deg` 118-120
- `_is_neutral_shadow` 123-125
- `_in_style_hue_band` 128-136
- `_alpha_iou_for_shift` 139-168
- `_find_best_alpha_alignment` 171-213
- `_finalize_2d_lut` 216-301
- `_lookup_2d_lut` 304-336
- `calibrate_recolor_profile` 339-500
- `can_pad_canvas` 503-512
- `pad_rgba_image` 515-523
- `pad_png_canvas` 526-539
- `recolor_png` 542-651
- cls `PaletteCalibration` 29-46
- cls `InvalidPNGHeader(ValueError)` 49-52
  - `__init__` 50-52
- consts: `LUT_V_BINS`, `LUT_S_BINS`, `ALIGN_MAX_SHIFT`, `ALIGN_MIN_ALPHA_IOU`

## `src/quria/gui/__init__.py` (5L) `[valid]`
> PySide6 Desktop Studio GUI for Quria: PriconneRe:TL Texture Studio.
- consts: `__all__`

## `src/quria/gui/jp_sources.py` (201L) `[valid]`
> Kyouka launcher settings and the shared Name / Serif source status.
- `sync_summary` 63-67
- cls `KyoukaSettings(QGroupBox)` 26-60
  - `__init__` 29-48
  - `populate` 50-53
  - `apply` 55-60
- cls `JPSourceBar(QWidget)` 70-201
  - `__init__` 73-95
  - prop `actionable` 97-105
  - `detected_root` 107-118
  - `refresh_discovery` 120-123
  - `reset` 125-130
  - `show_message` 132-145
  - `present` 147-172
  - `inspect_failure` 174-201

## `src/quria/gui/serif_tl.py` (76L) `[valid]`
> Serif GitHub settings and translation request presentation.
- `show_request` 55-76
- cls `TranslationSettings(QGroupBox)` 27-52
  - `__init__` 30-42
  - `populate` 44-47
  - `apply` 49-52

## `src/quria/gui/theme.py` (201L) `[valid]`
> Dark-slate + Priconne Gold/Pink QSS theme for Quria Texture Studio.
- consts: `COLOR_BG`, `COLOR_SURFACE`, `COLOR_SURFACE_ALT`, `COLOR_BORDER`, `COLOR_TEXT`, `COLOR_MUTED`, `COLOR_GOLD`, `COLOR_PINK`, `COLOR_GREEN`, `COLOR_AMBER`, `COLOR_RED`, `QURIA_STYLESHEET`

## `src/quria/gui/widgets.py` (366L) `[valid]`
> Custom PySide6 widgets: checkerboard transparency viewer, path/CDN rows, badg...
- `reveal_in_file_manager` 38-58
- `file_menu` 61-86
  - `reveal` 68-70
- `show_file_menu` 89-92
- `local_drop_path` 95-100
- `accept_path_drop` 103-106
- cls `CheckerboardImageWidget(QWidget)` 109-218
  - `__init__` 112-121
  - `set_image_path` 123-130
  - `_show_menu` 132-134
  - `_drag_mime` 136-141
  - `mousePressEvent` 143-148
  - `mouseReleaseEvent` 150-152
  - `mouseMoveEvent` 154-169
  - `set_zoom_mode` 171-173
  - `paintEvent` 175-218
- cls `SourcePickerRow(QWidget)` 221-344
  - `__init__` 226-281
  - `_drop_path` 283-287
  - `dragEnterEvent` 289-293
  - `dropEvent` 295-301
  - `_on_text_changed` 303-305
  - `_browse` 307-316
  - `set_values` 318-325
  - `local_value` 327-328
  - `cdn_value` 330-331
  - `set_status` 333-344
- cls `SummaryBadgeButton(QPushButton)` 347-366
  - `__init__` 350-358
  - `set_count` 360-361
  - `set_active` 363-366

## `src/quria/gui/workers.py` (24L) `[valid]`
> Background QThread worker for running Quria pipeline tasks without blocking t...
- cls `TaskWorker(QThread)` 10-24
  - `__init__` 13-18
  - `run` 20-24

## `src/quria/modules/__init__.py` (20L) `[valid]`
> Texture module plugins and default registry for Quria Texture Studio.
- `create_default_registry` 11-17
- consts: `__all__`

## `src/quria/modules/caravan/module.py` (194L) `[valid]`
> Local Caravan pipeline, review, and add-only promotion.
- `_existing` 24-29
- `_scan` 32-82
- `_promote` 85-111
- cls `CaravanTextureModule(TextureModule)` 114-194
  - `preflight` 121-122
  - `run` 124-136
  - `build_previews` 138-141
  - `promote` 143-157
  - `approve_reviewed` 159-173
  - `validate` 175-194

## `src/quria/modules/caravan/render.py` (100L) `[valid]`
> Render the English line against each JP banner's visible bounds.
- `caravan_font` 15-22
- `_lettering` 25-49
- `_outline` 52-66
- `render` 69-100
- consts: `SIZE`, `SCALE`

## `src/quria/modules/caravan/review.py` (102L) `[valid]`
> The current review inventory is the only source of promotable drafts.
- `save_work` 20-29
- `save_inventory` 32-42
- `inventory` 45-55
- `reviewed_bytes` 58-66
- `gallery` 69-102
  - `image` 74-82

## `src/quria/modules/caravan/sources.py` (157L) `[valid]`
> Local, read-only sources for Caravan. No Global counterpart is needed.
- `manual_files` 23-30
- `_alphaswap` 33-45
- `resolve` 101-132
- `preflight` 135-157
- cls `Inputs` 48-98
  - prop `manual` 59-61
  - prop `output` 63-65
  - prop `reports` 67-69
  - prop `drafts` 71-73
  - `inventory` 75-76
  - `translations` 78-98
- consts: `PREFIX`, `JP`, `MANUAL`

## `src/quria/modules/name/__init__.py` (23L) `[valid]`
> Name texture localization module for Quria Texture Studio.
- consts: `__all__`

## `src/quria/modules/name/assets.py` (240L) `[valid]`
> Active EN Name texture tree scanner and template selection helpers.
- `parse_texture_id` 40-43
- `scan_en_name_tree` 46-130
- `global_reference_path` 133-135
- `assert_reference_isolated` 138-150
  - `overlaps` 143-146
- `select_global_references` 153-180
- `build_template_index` 183-200
- `filter_voice_compatible_templates` 203-216
- `pick_best_template` 219-240
- cls `AssetInfo` 22-37
- consts: `CHARA_NAME_RE`

## `src/quria/modules/name/identity.py` (126L) `[valid]`
> Character identity resolution, collab/homonym isolation, and Round 6A display...
- `sanitize_folder_name` 46-53
- `matches_collab_suffix` 56-66
- `format_draft_display_name` 69-85
- `make_identity_resolver` 88-126
  - `resolve_character_identity` 91-124
- consts: `GARUPAN_TAG_RE`, `INVALID_FS_CHARS_RE`, `COLLAB_SUFFIX_MARKERS`, `WORD_BOUNDARY_COLLAB_MARKERS`

## `src/quria/modules/name/qc.py` (429L) `[valid]`
> Read-only Crunchyroll/Global vs freshly rendered Quria Name QC.
- `_qc_root` 47-60
- `_read_choices` 63-71
- `_image_source` 74-77
- `measure_qc_pair` 80-101
- `render_qc_html` 104-221
- `build_name_qc` 224-394
- `set_qc_selection` 397-429
- consts: `QC_FIELDS`, `CHOICES`

## `src/quria/modules/serif/__init__.py` (19L) `[valid]`
> Serif ('chara_serif_&lt;unit_id&gt;\[_&lt;nn&gt;\].png') texture localization...
- consts: `__all__`

## `src/quria/modules/serif/_ocr_worker.py` (84L) `[valid]`
> Manga OCR adapter. Also runs directly in an OCR venv without Quria installed.
- `prepare_banner` 16-47
- `load_engine` 50-61
- `recognize` 64-75

## `src/quria/modules/serif/assets.py` (191L) `[valid]`
> Active EN Serif texture tree scanner and filename/variant helpers.
- `parse_serif_filename` 48-55
- `format_variant_key` 58-62
- `variant_display_label` 65-67
- `serif_override_key` 70-72
- `scan_en_serif_tree` 75-178
- `external_references` 184-191
- cls `SerifAssetInfo` 28-45
  - prop `identity_key` 43-45
- consts: `CHARA_SERIF_RE`, `VARIANT_LABELS`, `ORGANIZED`

## `src/quria/modules/serif/dictionary.py` (139L) `[valid]`
> Lossless column and row handling for local Serif dictionary updates.
- `writable_dictionary` 26-34
- `guard_serif_output` 37-57
- cls `SerifCsv` 60-139
  - `__init__` 63-98
  - `_read` 100-101
  - `get` 103-107
  - `update` 109-125
  - `save` 127-139
- consts: `MASTER_FIELDS`, `_ALIASES`

## `src/quria/modules/serif/dimensions.py` (264L) `[valid]`
> Measure Serif ink, preserve lossless exports, and reproduce review transforms.
- `visible_box` 16-17
- `suspected_two_line` 20-31
- `_review_ink` 34-53
- `_normalized_row_alpha_profile` 56-65
- `_baseline_alignment_offset` 68-85
  - `overlap_score` 74-80
- `fit_ink_to_canvas` 88-126
- `review_transform_details` 139-201
- `review_transform` 204-207
- `measure` 226-246
- `read_rgba` 249-251
- `centered` 254-264
- cls `ReviewTransform` 129-136
- cls `Fit` 210-223
  - `offset` 218-223
- consts: `EDGE_ALPHA_THRESHOLD`, `MIN_WIDTH_SQUASH`, `MIN_HEIGHT_RATIO`

## `src/quria/modules/serif/layout.py` (120L) `[valid]`
> Empirical Serif banner renderer with a deterministic three-stage fit waterfall.
- `resolve_serif_font` 29-56
- `wrap_serif_lines` 63-64
- `render_serif_png` 67-120
- cls `SerifFitError(ValueError)` 59-60
- consts: `SERIF_PINK_FILL_STOPS`

## `src/quria/modules/serif/ocr.py` (245L) `[valid]`
> Incremental local transcription of Serif pipeline results. No staging or over...
- `normalize_ocr` 52-55
- `suspect_reason` 58-67
- `_recognize` 70-109
- `_transcription` 112-118
- `ocr_single_serif_image` 121-124
- `_targets` 136-192
- `run_serif_ocr` 195-245
- cls `OcrResult` 31-49
  - `summary` 43-49
- cls `_Target` 127-133

## `src/quria/modules/serif/text_resolver.py` (432L) `[valid]`
> Deterministic Serif JP-&gt;EN text resolver and UNMAPPED_TEXT guardrail.
- `normalize_multiline_text` 44-52
- `_jp_match_keys` 55-63
- `_parse_entry_key` 66-84
- `_parse_json_serif_payload` 87-143
  - `_ingest_entry_map` 96-113
- `_parse_csv_serif_dictionary` 146-181
- `_parse_txt_serif_dictionary` 184-228
- `load_character_txt_translations` 231-260
- `add_serif_override` 263-304
- cls `SerifTextResolution` 33-41
- cls `SerifTextResolver` 307-432
  - `__init__` 310-342
  - `_lookup_jp_in_map` 344-350
  - `resolve` 352-403
  - `resolve_transcription` 405-432
- consts: `_KEY_ID_VAR_RE`, `_SKIP_CHAR_TXT_PREFIXES`

## `src/quria/modules/serif/tl_sync.py` (421L) `[valid]`
> Serif translation requests, conditional GitHub checks and reviewed CSV imports.
- `_resolver` 42-48
- `_identity` 51-59
- `_atomic_write` 62-70
- `_candidates` 90-134
- `_prompt` 137-149
- `_write_batch` 152-165
- `export_serif_tl_batch` 168-199
- `_validated` 232-272
- `import_serif_tl_rows` 275-312
- `import_local_serif_csv` 315-320
- `_ledger` 323-328
- `_read_state` 331-336
- `_save_state` 339-340
- `check_github_serif_tl` 343-385
  - `ensure_active` 345-347
- `sync_github_serif_tl` 388-421
- cls `TranslationRequest` 73-87
  - `summary` 82-87
- cls `Batch` 202-206
- cls `ImportResult` 209-221
  - `summary` 219-221
- cls `TranslationCheck` 224-229
- consts: `INPUT`, `OUTPUT`, `INLINE_LIMIT`

## `src/quria/version.py` (45L) `[valid]`
> Canonical semantic version (x.y.z) for Quria: PriconneRe:TL Texture Studio.
- `parse_version` 16-25
- `validate_version` 28-31
- `bump_patch` 34-37
- consts: `VERSION`, `_VERSION_PATTERN`, `__all__`

## `tests/fixtures.py` (485L) `[valid]`
> Offline synthetic PNG, modified DB, raw Cygames JP-only DB, and dictionary fi...
- `_png_chunk` 18-20
- `write_solid_rgba_png` 23-36
- `write_multitone_nameplate_png` 39-63
- `create_modified_fixture_db` 121-157
- `create_raw_cygames_jp_db` 160-238
- `write_fixture_dictionaries` 241-363
- `populate_sample_workspace` 366-485
- consts: `FIXTURE_UNIT_ROWS`

## `tests/test_database_and_resolver.py` (140L) `[valid]`
> Offline tests for schema-adaptive DB loader, 4-stage JP-&gt;EN resolver, and...
- cls `TestDatabaseAndResolver(unittest.TestCase)` 29-136
  - `setUp` 30-39
  - `tearDown` 41-42
  - `test_modified_and_raw_cygames_jp_db_resolve_identically` 44-102
  - `test_add_jp_override_resolves_previously_unmapped_name` 104-118
  - `test_va_translation_macrons_and_mao_protection` 120-136

## `tests/test_gallery_and_cli.py` (161L) `[valid]`
> Offline tests for Base64 portable HTML gallery integrity, contact sheets, and...
- cls `TestGalleryAndCLI(unittest.TestCase)` 23-157
  - `setUp` 24-26
  - `tearDown` 28-29
  - `test_build_cli_command_serif_qc_flags_and_independent_font` 31-52
  - `test_cli_run_and_qc_survive_strict_cp932_streams` 54-94
    - cls `StrictCp932` 55-67
      - `__init__` 58-59
      - `write` 61-64
      - `flush` 66-67
  - `test_cli_init_config_and_preflight_missing_folder` 96-105
  - `test_portable_base64_html_survives_moving_and_deleting_png_folders` 107-157

## `tests/test_global_reference_audit.py` (119L) `[valid]`
> Regression coverage for external originals, fallback and reference-first triage.
- cls `TestGlobalReferenceAudit(unittest.TestCase)` 22-119
  - `setUp` 23-32
  - `tearDown` 34-35
  - `_populate_originals` 37-40
  - `test_external_originals_reclassify_installed_assets_without_modification` 42-82
  - `test_empty_original_folder_uses_repository_global_only` 84-99
  - `test_qc_uses_same_external_originals_and_config_round_trip` 101-113
  - `test_original_folder_and_staging_cannot_overlap` 115-119

## `tests/test_jp_check.py` (536L) `[valid]`
> Offline tests for 'quria jp check': Kyouka boundary, JP coverage, and CLI con...
- `check_db_payload` 82-105
- `inventory_payload` 108-133
- cls `JpCheckFixture(unittest.TestCase)` 150-532
  - `setUp` 151-161
  - `tearDown` 163-164
  - `write_json` 166-171
  - `respond_ok` 173-179
  - `config` 181-198
  - `test_complete_coverage_reports_versions_and_no_missing` 200-210
  - `test_missing_serif_variant_is_the_only_reported_gap` 212-218
  - `test_undecodable_png_still_counts_as_present` 220-226
  - `test_duplicate_and_malformed_bundles_are_unresolved_not_missing` 228-247
  - `test_missing_master_db_reports_missing_status` 249-256
  - `test_mismatched_db_path_is_rejected` 258-266
  - `test_missing_kyouka_root_and_missing_launcher_file` 268-276
  - `test_offline_fresh_instance_reports_unknown_then_cached_reuse` 278-297
  - `test_offline_cache_is_scoped_to_root_and_truth_version` 299-346
  - `test_version_pin_marks_pinned_and_skips_remote` 348-354
  - `test_update_available_without_warnings_uses_remote_version` 356-362
  - `test_update_available_with_warnings_is_treated_as_offline` 364-373
  - `test_old_kyouka_application_version_blocks_coverage` 375-379
  - `test_timeout_bad_json_and_launcher_failures` 381-409
  - `test_inventory_mismatch_and_bad_records` 411-427
  - `test_check_is_read_only_for_db_config_and_textures` 429-443
  - `test_kyouka_sync_config_parse_validation` 445-457
  - `test_cli_text_and_json_output_and_exit_codes` 459-532
- consts: `STUB_LAUNCHER`, `VERSION`, `APP_VERSION`, `FULL_BUNDLES`, `FULL_PNGS`

## `tests/test_name_qc.py` (177L) `[valid]`
> Offline Name QC integration and protected-asset regression tests.
- cls `TestNameQc(unittest.TestCase)` 18-173
  - `setUp` 20-26
  - `tearDown` 28-29
  - `test_existing_official_gets_candidate_and_portable_html_without_modification` 31-46
  - `test_qc_metrics_identical_pixels_and_transparent_rgb` 48-59
  - `test_repeat_benchmark_preserves_evidence_and_measures_fresh_render` 61-78
  - `test_proposal_is_non_destructive_and_survives_regeneration` 80-90
  - `test_selection_preserves_relative_html_and_accepts_override` 92-113
  - `test_manual_is_excluded_and_unsafe_choice_rejected` 115-124
  - `test_wrong_serif_or_provenance_root_and_empty_qc_are_rejected` 126-135
  - `test_nested_jp_source_works_in_run_preview_and_validation` 137-149
  - `test_empty_jp_source_cannot_generate_empty_gallery` 151-162
  - `test_cli_qc_with_ids` 164-173

## `tests/test_pipeline_and_guards.py` (215L) `[valid]`
> Offline tests for pure 4-folder provenance, Global/Manual guards, promotion,...
- cls `TestPipelineAndGuards(unittest.TestCase)` 28-211
  - `setUp` 29-31
  - `tearDown` 33-34
  - `test_protected_folder_guard_enforces_global_and_manual_policies` 36-64
  - `test_run_stages_exact_match_without_touching_active_provenance_folders` 66-148
  - `test_va_parity_validator_rejects_conflicting_voices` 150-162
  - `test_approve_single_ignores_excluded_ids_but_blocks_active_ids` 164-196
  - `test_promote_refuses_to_overwrite_existing_global_file` 198-211

## `tests/test_recolor_and_typography.py` (180L) `[valid]`
> Offline tests for Round 6A 2D LUT recoloring, canvas padding, and typography/...
- cls `TestRecolorAndTypography(unittest.TestCase)` 29-176
  - `setUp` 31-33
  - `tearDown` 35-36
  - `test_2d_lut_recolor_and_padding_preserves_alpha_and_neutral_shadow` 38-72
  - `test_round6a_typography_macrons_zero_clipping_and_wide_halo` 74-176
    - `measure_solid_bands` 83-95

## `tests/test_serif_dimensions.py` (372L) `[valid]`
> Offline coverage for Serif source routing, triage and promotion.
- `banner` 19-25
- `assert_nonempty_canvas_fit` 28-35
- cls `TestSerifDimensions(unittest.TestCase)` 38-372
  - `setUp` 39-48
  - `run_offline` 50-53
  - `validate` 55-56
  - `test_mixed_sources_and_manual_priority` 58-97
  - `test_pad_trim_exact_and_stale_outputs` 99-130
  - `test_dimension_and_pixel_validator` 132-157
  - `test_crunchyroll_priority_over_promoted_global_and_reimage_reproduction` 159-233
  - `test_squeeze_and_overflow` 235-272
  - `test_two_line_hold_and_verified_replacement` 274-294
  - `test_separated_bands_and_detached_dots` 296-304
  - `test_width_only_squash_floor_and_height` 306-334
  - `test_render_limits` 336-372

## `tests/test_serif_module.py` (498L) `[valid]`
> 100% offline unit & integration tests for the Serif texture localization module.
- `_build_serif_workspace` 44-148
- cls `TestSerifModule(unittest.TestCase)` 151-494
  - `setUp` 152-154
  - `tearDown` 156-157
  - `test_filename_parsing_and_recursive_discovery` 159-182
  - `test_serif_layout_zero_clipping_and_gradient_palette` 184-227
  - `test_full_serif_run_guardrail_roundtrip_validate_and_promote` 229-356
  - `test_serif_cli_round_trip_and_override_helper` 358-379
  - `test_zero_duplicate_validation_consistent_with_alphaswap_scope` 381-408
  - `test_serif_alphaswap_keys_match_ordinal_recursive_loader_scope` 410-458
  - `test_independent_name_and_serif_reference_resolution` 460-494

## `tests/test_serif_ocr.py` (157L) `[valid]`
> Local Serif OCR contracts. No native OCR packages, real data, or Qt required.
- cls `SerifOcrTests(unittest.TestCase)` 21-157
  - `setUp` 22-52
  - `test_alpha_crop_and_single_image_is_preview_only` 54-63
  - `test_character_match_and_idempotent_rerun` 65-81
  - `test_refresh_preserves_english_notes_and_other_rows` 83-95
  - `test_manual_override_is_excluded_even_when_refreshing` 97-105
  - `test_configured_worker_and_empty_read` 107-119
  - `test_missing_engine_cli_single_json` 121-130
  - `test_concurrent_edit_survives_and_duplicate_keys_fail_closed` 132-148
    - `edit_during_ocr` 136-138
  - `test_stale_input_and_protected_destination` 150-157

## `tests/test_serif_plugin_and_gui_smoke.py` (531L) `[valid]`
> Offline tests for active Serif plugin contract and offscreen PySide6 desktop...
- cls `TestSerifPluginAndGuiSmoke(unittest.TestCase)` 27-527
  - `setUp` 28-30
  - `tearDown` 32-33
  - `test_serif_module_active_contract_and_preflight` 35-50
  - `test_pyside6_gui_offscreen_smoke` 52-330
  - `test_picker_drop_discovery_and_db_switch` 332-384
    - `drop` 355-362
  - `test_jp_sync_gui_lifecycle_and_recovery` 386-527
    - `wait_for` 406-413
    - `delayed_check` 419-423
    - `gated_sync` 471-475

## `tests/test_serif_qc.py` (328L) `[valid]`
> Offline Serif QC, glyph fallback, and configuration regressions.
- cls `TestSerifQC(unittest.TestCase)` 40-324
  - `setUp` 42-63
  - `tearDown` 65-66
  - `_build` 68-73
  - `test_auto_per_glyph_fallback_renders_symbol_suite_and_explicit_empty_reports_missing` 75-113
  - `test_midstring_ornamental_fallback_preserves_following_text` 115-134
  - `test_mixed_fallback_symbols_keep_text_runs_on_both_sides` 136-154
  - `test_star_caption_fallback_runs_in_ui_and_serif_contact_sheet` 156-206
    - `capture_render` 178-181
  - `test_paired_and_dictionary_only_synthetic_entries_and_reference_dimension_mismatch` 208-225
  - `test_text_source_precedence_and_template_sort_order` 227-261
  - `test_html_modes_selection_contact_sheet_and_protected_provenance` 263-306
  - `test_independent_serif_font_precedence_and_default_schema_parity` 308-324
- consts: `SYMBOLS`

## `tests/test_serif_review.py` (410L) `[valid]`
> Review transformations, correction holds and browser CSV round trips.
- `test_unwrap_pixels_and_limits` 19-35
- `test_residue_review_preserves_antialias` 38-51
- `test_serif_gallery_source_reference_output_order_and_details` 55-142
- `test_serif_gallery_four_slot_comparison_and_existing_badge` 145-229
- `test_validator_accepts_10_percent_review_and_rejects_below_floor` 232-268
- cls `TestReviewWorkflow(unittest.TestCase)` 271-410
  - `test_override_failure_removes_old_stitch` 275-289
  - `test_gallery_csv_executes_and_imports` 291-329
  - `test_review_cannot_be_relabelled_lossless` 331-344
  - `test_dictionary_does_not_replace_successful_stitch` 346-353
  - `test_cleaned_residue_routes_only_to_refit` 355-368
  - `test_validator_rejects_manual_and_root_sources_for_global_or_refit` 370-400
  - `test_lossless_original_takes_priority_over_cleanup` 402-410

## `tests/test_serif_tl.py` (193L) `[valid]`
> Offline translation loop contracts. No network, local credentials or Qt requi...
- `response` 33-36
- `http_error` 39-40
- cls `SerifTranslationTests(unittest.TestCase)` 43-193
  - `setUp` 44-59
  - `test_portable_settings_allowlist` 61-70
  - `test_inline_export` 72-86
  - `test_pinned_put_and_redacted_fallback` 88-106
  - `test_noninteractive_credential_fallback` 108-117
  - `test_pending_survives_304_then_idempotent` 119-139
  - `test_changed_blob_and_stale_review` 141-155
    - `entry` 144-145
  - `test_local_cli_validation_merge_and_force` 157-182
  - `test_conflicts_manual_override_and_protected_paths` 184-193
- consts: `HEADER`, `NAME`, `SECRET`, `SHA`

## `tests/test_serif_waterfall.py` (320L) `[valid]`
> Offline coverage for the zero-margin Serif fit waterfall and gallery provenan...
- `solid` 17-22
- `_assert_nonempty_canvas_fit` 25-32
- `_profile_band` 35-46
- `_capture_stitch` 49-78
  - `capture_fit` 55-62
- `test_two_line_stitch_aligns_shared_x_height_and_baselines` 81-90
- `test_fit_ink_to_canvas_does_not_inject_artificial_edge_alpha` 93-106
- `test_zero_margin_lossless_exact_and_horizontal_pad_promote_to_global` 109-134
- `test_existing_en_over_limit_proposal_is_reproduced_and_held_from_bulk_promote` 137-164
- `test_three_stage_waterfall_boundaries_and_over_limit_layout_proposal` 167-222
- `test_github_raw_url_detection_is_offline_and_encodes_path_segments` 225-251
- `test_serif_gallery_shows_metrics_copy_buttons_and_local_only_repo_states` 254-320

## `tests/test_shared_module_roots.py` (92L) `[valid]`
> Shared-root path routing regressions with offline miniature repository trees.
- cls `TestSharedModuleRoots(unittest.TestCase)` 17-92
  - `setUp` 18-36
  - `tearDown` 38-39
  - `test_mode_switch_routes_both_roots_without_mutating_settings` 41-54
  - `test_old_module_and_provenance_paths_migrate_when_loading` 56-69
  - `test_name_run_and_qc_use_canonical_subtrees_not_other_modules` 71-83
  - `test_missing_module_does_not_fall_back_to_other_module` 85-92

## `tests/test_versioning_and_governance.py` (180L) `[valid]`
> Offline tests for canonical x.y.z versioning, post-merge auto-bump script, an...
- `_load_bump_script` 25-31
- cls `TestVersioningAndGovernance(unittest.TestCase)` 34-176
  - `test_canonical_version_validation_and_patch_bump` 35-50
  - `test_pyproject_uses_dynamic_canonical_version` 52-66
  - `test_cli_version_flag_matches_canonical_version` 68-74
  - `test_gallery_html_stamps_quria_version_identity` 76-82
  - `test_bump_version_script_increments_once_and_is_idempotent` 84-160
  - `test_governance_files_and_optional_workflow_contract` 162-176
- consts: `ROOT`, `SRC_DIR`

## No declarations (`[no_declarations]`)
- `src/quria/__main__.py` (10L)

- Collapsed 2 empty `__init__.py` file(s) (`[no_declarations]`).
