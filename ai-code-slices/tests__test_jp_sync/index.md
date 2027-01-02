# `tests/test_jp_sync.py` — 889L | 35.6 KB | `python_ast` (valid) | Base: `f508ede` | sha256-lf:1ff325705323
> Cite original lines (`orig_line = slice_start + local_line - 1`).

## Context
- **Imports:** `__future__`, `base64`, `hashlib`, `io`, `json`, `sys`, `tempfile`, `unittest`, `contextlib`, `pathlib`, `quria`
- **Classes (8):**
  - `JpSyncFixture(unittest.TestCase)` L326-386 [1]
  - `TestJpSyncHappyPath(JpSyncFixture)` L389-424 [1]
  - `TestJpSyncRepair(JpSyncFixture)` L427-485 [2]
  - `TestJpSyncPreflight(JpSyncFixture)` L488-556 [2]
  - `TestJpSyncDbUpdate(JpSyncFixture)` L559-638 [2]
  - `TestJpSyncExtraction(JpSyncFixture)` L641-765 [2]
  - `TestJpSyncCli(JpSyncFixture)` L768-847 [2]
  - `TestConfigRoundTrip(JpSyncFixture)` L850-885 [2]

## Slices

| # | Slice | Orig Lines | KB | Span |
|---:|---|---:|---:|---|
| 1 | [`01_L1-426.py.txt`](01_L1-426.py.txt) | 1-426 | 14.7 | module: `check_db_payload`..`test_unrelated_files_are_untouched` (16) |
| 2 | [`02_L427-889.py.txt`](02_L427-889.py.txt) | 427-889 | 20.8 | module: `test_corrupt_png_is_untouched_without_repair_flag`..`test_default_config_has_empty_kyouka_sync` (37) |

## Symbols

### `module`
- `check_db_payload` 234-257 [1]
- `update_payload` 260-274 [1]
- `inventory_payload` 277-302 [1]
- `bundle_png` 305-306 [1]
- `bundle_family` 309-310 [1]

### `class JpSyncFixture` (326-386) [1]
- `setUp` 327-337 [1]
- `tearDown` 339-340 [1]
- `write_json` 342-347 [1]
- `png_path` 349-350 [1]
- `write_png` 352-356 [1]
- `respond_ok` 358-366 [1]
- `config` 368-381 [1]
- `gaps` 383-386 [1]

### `class TestJpSyncHappyPath` (389-424) [1]
- `test_missing_png_is_extracted_and_second_run_is_noop` 390-400 [1]
- `test_complete_inventory_is_noop` 402-408 [1]
- `test_unrelated_files_are_untouched` 410-424 [1]

### `class TestJpSyncRepair` (427-485) [2]
- `test_corrupt_png_is_untouched_without_repair_flag` 428-435 [2]
- `test_corrupt_png_is_replaced_with_repair_flag` 437-443 [2]
- `test_healthy_png_repair_is_noop` 445-452 [2]
- `test_repair_rejects_paths_outside_canonical_inventory` 454-462 [2]
- `test_repair_aborts_when_destination_changes_during_extraction` 464-474 [2]
- `test_repair_records_failure_when_destination_disappears` 476-485 [2]

### `class TestJpSyncPreflight` (488-556) [2]
- `test_version_pin_blocks_sync` 489-493 [2]
- `test_incompatible_kyouka_settings_block_sync` 495-509 [2]
- `test_old_kyouka_application_version_blocked` 511-515 [2]
- `test_offline_fallback_blocked` 517-521 [2]
- `test_ambiguous_update_available_with_warnings_blocked` 523-532 [2]
- `test_mismatched_db_path_blocked` 534-541 [2]
- `test_empty_inventory_blocked` 543-547 [2]
- `test_inventory_mismatch_blocked` 549-556 [2]

### `class TestJpSyncDbUpdate` (559-638) [2]
- `respond_update_available` 560-570 [2]
- `test_successful_update_reprobes_and_completes` 572-580 [2]
- `test_failed_update_is_reprobed` 582-590 [2]
- `test_update_with_wrong_provider_rejected` 592-600 [2]
- `test_update_with_stale_truth_version_rejected` 602-609 [2]
- `test_shared_readers_block_exclusive_replacement` 611-629 [2]
- `test_concurrent_sync_rejected_by_kyouka_lock` 631-638 [2]

### `class TestJpSyncExtraction` (641-765) [2]
- `test_transport_error_is_partial_not_fatal` 642-663 [2]
- `test_retryable_conversion_failure_is_retried_once` 665-676 [2]
- `test_duplicate_result_row_rejected` 678-683 [2]
- `test_wrong_output_dir_rejected` 685-690 [2]
- `test_wrong_effective_settings_rejected` 692-700 [2]
- `test_missing_result_row_reported_as_failed` 702-722 [2]
- `test_cancelled_sync_reports_cancelled` 724-734 [2]
- `test_keyboard_interrupt_reports_cancelled` 736-743 [2]
- `test_malformed_kyouka_json_is_sanitized_error` 745-750 [2]
- `test_bundle_selection_limit_enforced` 752-757 [2]
- `test_policy_skip_in_kyouka_config_rejected` 759-765 [2]

### `class TestJpSyncCli` (768-847) [2]
- `write_config_file` 769-783 [2]
- `test_cli_text_and_json_and_exit_codes` 785-833 [2]
- `test_cli_repair_flag_round_trip` 835-847 [2]

### `class TestConfigRoundTrip` (850-885) [2]
- `test_kyouka_sync_and_sources_survive_save_load` 851-880 [2]
- `test_default_config_has_empty_kyouka_sync` 882-885 [2]
