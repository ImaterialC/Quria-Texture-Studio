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

## `src/quria/cli/main.py` (468L) `[valid]`
> Headless CLI entry point for Quria: PriconneRe:TL Texture Studio (by Cornelia).
- `_parse_id_list` 26-34
- `_apply_source_override` 37-46
- `_load_and_override_config` 49-106
- `build_cli_command` 109-167
- `_add_common_source_flags` 170-191
- `build_parser` 194-275
- `main` 278-464

## `src/quria/core/__init__.py` (104L) `[valid]`
> Shared infrastructure layer for Quria: PriconneRe:TL Texture Studio.
- consts: `__all__`

## `src/quria/core/config.py` (628L) `[valid]`
> Movable path & CDN configuration schema, loader, and preflight validator.
- `_parse_source_spec` 239-251
- `config_from_dict` 254-307
- `load_config` 310-320
- `save_config` 323-332
- `read_packaged_default` 335-341
- `init_default_config` 344-379
- `_check_source_item` 382-428
- `discover_jp_textures` 431-460
- `check_jp_texture_matches` 463-491
- `run_preflight` 494-628
- cls `SourceSpec` 21-38
  - `normalized_prefer` 29-31
  - `resolved_local_path` 33-38
- cls `SourcesConfig` 41-55
- cls `OutputsConfig` 58-67
- cls `PipelineOptions` 70-82
- cls `QuriaConfig` 85-194
  - prop `base_dir` 96-100
  - `resolve_path` 102-107
  - `normalize_shared_roots` 109-123
  - `jp_source_for` 125-130
  - prop `global_name_reference_path` 132-142
  - prop `global_serif_reference_path` 144-152
  - prop `reference_audit` 154-157
  - prop `active_en_path` 159-161
  - `active_en_path_for` 163-165
  - prop `work_path` 167-169
  - `work_path_for` 171-177
  - prop `name_overrides_path` 179-181
  - prop `serif_overrides_path` 183-185
  - prop `font_file_path` 187-189
  - `to_dict` 191-194
- cls `PreflightItem` 197-206
- cls `PreflightReport` 209-236
  - prop `ok` 215-221
  - prop `missing_required` 223-229
  - `summary_lines` 231-236
- consts: `PREFER_MODES`, `_SKIP_WALK_DIRS`

## `src/quria/core/database.py` (456L) `[valid]`
> Schema-adaptive read-only SQLite master.db loader.
- `open_sqlite_readonly` 78-89
- `detect_db_schema` 92-135
- `has_duo_marker` 138-140
- `detect_known_collab_names` 149-175
- `load_master_db` 178-456
- cls `DatabaseSchemaInfo` 37-48
- cls `UnitRecord` 51-75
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

## `src/quria/core/module_paths.py` (67L) `[valid]`
> Deterministic module routing from shared datamine and translation roots.
- `module_folder` 11-15
- `translation_repo_root` 18-24
- `datamine_root` 27-36
- `resolve_en_module` 39-55
- `resolve_jp_module` 58-67
- consts: `ALPHA_PARTS`, `MODULE_FOLDERS`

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

## `src/quria/core/plugin.py` (184L) `[valid]`
> Clean TextureModule plugin contract & registry ready for Serif cloning.
- cls `TriageDecision` 21-83
- cls `RunResult` 86-95
- cls `PromoteResult` 98-106
- cls `TextureModule(ABC)` 109-164
  - `preflight` 119-121
  - `run` 123-134
  - `promote` 136-149
  - `build_previews` 151-160
  - `validate` 162-164
- cls `ModuleRegistry` 167-184
  - `__init__` 170-171
  - `register` 173-174
  - `get` 176-181
  - `list_modules` 183-184
- consts: `BUCKET_EXISTING`, `BUCKET_EXACT_MATCH`, `BUCKET_NEEDS_RECOLOR`, `BUCKET_MISSING_MASTER`, `BUCKET_UNMAPPED_TEXT`, `BUCKET_SPECIAL_STYLE`

## `src/quria/core/recolor.py` (645L) `[valid]`
> 2D (V, S) HSV LUT Pink &lt;-&gt; Golden recolor engine & transparent canvas p...
- `read_png_dimensions` 49-56
- `_iter_image_pixels` 59-63
- `classify_png_palette` 66-95
- `_circular_mean_deg` 98-109
- `_hue_diff_deg` 112-114
- `_is_neutral_shadow` 117-119
- `_in_style_hue_band` 122-130
- `_alpha_iou_for_shift` 133-162
- `_find_best_alpha_alignment` 165-207
- `_finalize_2d_lut` 210-295
- `_lookup_2d_lut` 298-330
- `calibrate_recolor_profile` 333-494
- `can_pad_canvas` 497-506
- `pad_rgba_image` 509-517
- `pad_png_canvas` 520-533
- `recolor_png` 536-645
- cls `PaletteCalibration` 29-46
- consts: `LUT_V_BINS`, `LUT_S_BINS`, `ALIGN_MAX_SHIFT`, `ALIGN_MIN_ALPHA_IOU`

## `src/quria/core/typography.py` (611L) `[valid]`
> Round 6A 2x-supersampled Pillow typography, gradient, and luminous halo rende...
- `resolve_draft_font` 62-99
- `_apply_edge_feather` 102-135
  - `_ramp` 106-112
- `_interpolate_gradient_color` 138-158
- `_make_vertical_gradient_rgb` 161-176
- `_composite_centered_x` 179-188
- `_render_mask_styled_line` 191-252
- `_solve_font_size_for_cap_height` 255-266
- `_measure_line1` 269-331
- `_measure_line2` 334-353
- `render_draft_png` 356-611
  - `_place_line2` 433-449
- consts: `DRAFT_GOLDEN_FILL_STOPS`, `DRAFT_GOLDEN_STROKE_L1_STOPS`, `DRAFT_GOLDEN_STROKE_L2_STOPS`, `DRAFT_PINK_FILL_STOPS`, `DRAFT_PINK_STROKE_L1_STOPS`, `DRAFT_PINK_STROKE_L2_STOPS`

## `src/quria/gui/__init__.py` (5L) `[valid]`
> PySide6 Desktop Studio GUI for Quria: PriconneRe:TL Texture Studio.
- consts: `__all__`

## `src/quria/gui/theme.py` (201L) `[valid]`
> Dark-slate + Priconne Gold/Pink QSS theme for Quria Texture Studio.
- consts: `COLOR_BG`, `COLOR_SURFACE`, `COLOR_SURFACE_ALT`, `COLOR_BORDER`, `COLOR_TEXT`, `COLOR_MUTED`, `COLOR_GOLD`, `COLOR_PINK`, `COLOR_GREEN`, `COLOR_AMBER`, `COLOR_RED`, `QURIA_STYLESHEET`

## `src/quria/gui/widgets.py` (208L) `[valid]`
> Custom PySide6 widgets: checkerboard transparency viewer, path/CDN rows, badg...
- cls `CheckerboardImageWidget(QWidget)` 23-88
  - `__init__` 26-31
  - `set_image_path` 33-39
  - `set_zoom_mode` 41-43
  - `paintEvent` 45-88
- cls `SourcePickerRow(QWidget)` 91-186
  - `__init__` 96-147
  - `_browse` 149-158
  - `set_values` 160-167
  - `local_value` 169-170
  - `cdn_value` 172-173
  - `set_status` 175-186
- cls `SummaryBadgeButton(QPushButton)` 189-208
  - `__init__` 192-200
  - `set_count` 202-203
  - `set_active` 205-208

## `src/quria/gui/workers.py` (26L) `[valid]`
> Background QThread worker for running Quria pipeline tasks without blocking t...
- cls `TaskWorker(QThread)` 10-26
  - `__init__` 16-19
  - `run` 21-26

## `src/quria/modules/__init__.py` (18L) `[valid]`
> Texture module plugins and default registry for Quria Texture Studio.
- `create_default_registry` 10-15
- consts: `__all__`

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

## `src/quria/modules/serif/assets.py` (185L) `[valid]`
> Active EN Serif texture tree scanner and filename/variant helpers.
- `parse_serif_filename` 48-55
- `format_variant_key` 58-62
- `variant_display_label` 65-67
- `serif_override_key` 70-72
- `scan_en_serif_tree` 75-172
- `external_references` 178-185
- cls `SerifAssetInfo` 28-45
  - prop `identity_key` 43-45
- consts: `CHARA_SERIF_RE`, `VARIANT_LABELS`, `ORGANIZED`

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

## `src/quria/modules/serif/layout.py` (107L) `[valid]`
> Empirical Serif banner renderer with a deterministic three-stage fit waterfall.
- `resolve_serif_font` 27-54
- `wrap_serif_lines` 61-62
- `render_serif_png` 65-107
- cls `SerifFitError(ValueError)` 57-58
- consts: `SERIF_PINK_FILL_STOPS`

## `src/quria/modules/serif/text_resolver.py` (426L) `[valid]`
> Deterministic Serif JP-&gt;EN text resolver and UNMAPPED_TEXT guardrail.
- `normalize_multiline_text` 41-49
- `_jp_match_keys` 52-60
- `_parse_entry_key` 63-81
- `_parse_json_serif_payload` 84-140
  - `_ingest_entry_map` 93-110
- `_parse_csv_serif_dictionary` 143-178
- `_parse_txt_serif_dictionary` 181-225
- `load_character_txt_translations` 228-257
- `add_serif_override` 260-301
- cls `SerifTextResolution` 30-38
- cls `SerifTextResolver` 304-426
  - `__init__` 307-339
  - `_lookup_jp_in_map` 341-347
  - `resolve` 349-426
- consts: `_KEY_ID_VAR_RE`, `_SKIP_CHAR_TXT_PREFIXES`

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

## `tests/test_gallery_and_cli.py` (95L) `[valid]`
> Offline tests for Base64 portable HTML gallery integrity, contact sheets, and...
- cls `TestGalleryAndCLI(unittest.TestCase)` 22-91
  - `setUp` 23-25
  - `tearDown` 27-28
  - `test_cli_init_config_and_preflight_missing_folder` 30-39
  - `test_portable_base64_html_survives_moving_and_deleting_png_folders` 41-91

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

## `tests/test_serif_dimensions.py` (270L) `[valid]`
> Offline coverage for Serif source routing, triage and promotion.
- `banner` 19-25
- `assert_nonempty_canvas_fit` 28-35
- cls `TestSerifDimensions(unittest.TestCase)` 38-270
  - `setUp` 39-48
  - `run_offline` 50-53
  - `validate` 55-56
  - `test_mixed_sources_and_manual_priority` 58-89
  - `test_pad_trim_exact_and_stale_outputs` 91-115
  - `test_dimension_and_pixel_validator` 117-138
  - `test_squeeze_and_overflow` 140-170
  - `test_two_line_hold_and_verified_replacement` 172-192
  - `test_separated_bands_and_detached_dots` 194-202
  - `test_width_only_squash_floor_and_height` 204-232
  - `test_render_limits` 234-270

## `tests/test_serif_module.py` (360L) `[valid]`
> 100% offline unit & integration tests for the Serif texture localization module.
- `_build_serif_workspace` 44-148
- cls `TestSerifModule(unittest.TestCase)` 151-356
  - `setUp` 152-154
  - `tearDown` 156-157
  - `test_filename_parsing_and_recursive_discovery` 159-182
  - `test_serif_layout_zero_clipping_and_gradient_palette` 184-227
  - `test_full_serif_run_guardrail_roundtrip_validate_and_promote` 229-333
  - `test_serif_cli_round_trip_and_override_helper` 335-356

## `tests/test_serif_plugin_and_gui_smoke.py` (207L) `[valid]`
> Offline tests for active Serif plugin contract and offscreen PySide6 desktop...
- cls `TestSerifPluginAndGuiSmoke(unittest.TestCase)` 27-203
  - `setUp` 28-30
  - `tearDown` 32-33
  - `test_serif_module_active_contract_and_preflight` 35-50
  - `test_pyside6_gui_offscreen_smoke` 52-203

## `tests/test_serif_review.py` (290L) `[valid]`
> Review transformations, correction holds and browser CSV round trips.
- `test_unwrap_pixels_and_limits` 19-35
- `test_residue_review_preserves_antialias` 38-51
- `test_serif_gallery_source_reference_output_order_and_details` 55-142
- `test_validator_accepts_10_percent_review_and_rejects_below_floor` 145-181
- cls `TestReviewWorkflow(unittest.TestCase)` 184-290
  - `test_override_failure_removes_old_stitch` 188-202
  - `test_gallery_csv_executes_and_imports` 204-242
  - `test_review_cannot_be_relabelled_lossless` 244-257
  - `test_dictionary_does_not_replace_successful_stitch` 259-266
  - `test_cleaned_residue_routes_only_to_reimage` 268-280
  - `test_lossless_original_takes_priority_over_cleanup` 282-290

## `tests/test_serif_waterfall.py` (318L) `[valid]`
> Offline coverage for the zero-margin Serif fit waterfall and gallery provenan...
- `solid` 17-22
- `_assert_nonempty_canvas_fit` 25-32
- `_profile_band` 35-46
- `_capture_stitch` 49-78
  - `capture_fit` 55-62
- `test_two_line_stitch_aligns_shared_x_height_and_baselines` 81-90
- `test_fit_ink_to_canvas_does_not_inject_artificial_edge_alpha` 93-106
- `test_zero_margin_lossless_exact_and_horizontal_pad_promote_to_global` 109-134
- `test_existing_en_over_limit_proposal_is_reproduced_and_held_from_bulk_promote` 137-162
- `test_three_stage_waterfall_boundaries_and_over_limit_layout_proposal` 165-220
- `test_github_raw_url_detection_is_offline_and_encodes_path_segments` 223-249
- `test_serif_gallery_shows_metrics_copy_buttons_and_local_only_repo_states` 252-318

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

- Collapsed 1 empty `__init__.py` file(s) (`[no_declarations]`).
