# `src/quria/gui/main_window.py` — 1468L | 69.2 KB | `python_ast` (valid) | Base: `c3e6015` | sha256-lf:170848f744bd
> Cite original lines (`orig_line = slice_start + local_line - 1`). Cross-slice: `QuriaMainWindow` [1-3]

## Context
- **Imports:** `__future__`, `sys`, `collections`, `copy`, `pathlib`, `typing`, `PySide6`, `quria`
- **Classes (2):**
  - `SerifOverrideDialog(QDialog)` L68-105 [1]
  - `QuriaMainWindow(QMainWindow)` L108-1460 [1-3]

## Slices

| # | Slice | Orig Lines | KB | Span |
|---:|---|---:|---:|---|
| 1 | [`01_L1-537.py.txt`](01_L1-537.py.txt) | 1-537 | 23.7 | module: `__init__`..`_build_pipeline_workspace` (7) |
| 2 | [`02_L538-1004.py.txt`](02_L538-1004.py.txt) | 538-1004 | 22.7 | QuriaMainWindow: `_build_qc_workspace`..`_save_config_dialog` (22) |
| 3 | [`03_L1005-1468.py.txt`](03_L1005-1468.py.txt) | 1005-1468 | 22.8 | QuriaMainWindow: `_init_config_dialog`..`launch_gui` (19) |

## Symbols

### `module`
- `launch_gui` 1463-1468 [3]

### `class SerifOverrideDialog` (68-105) [1]
- `__init__` 71-102 [1]
- `values` 104-105 [1]

### `class QuriaMainWindow` (108-1460) [1-3]
- `__init__` 111-142 [1]
- prop `active_module_id` 144-146 [1]
- `_build_ui` 148-357 [1]
- `_toggle_sources_drawer` 359-367 [1]
- `_build_pipeline_workspace` 369-536 [1]
- `_build_qc_workspace` 538-613 [2]
- `_run_quality_control_all` 615-618 [2]
- `_open_qc_history` 620-625 [2]
- `_generate_qc_async` 627-653 [2]
- `_open_report` 655-660 [2]
- `_show_report_dialog` 662-673 [2]
- `_open_qc_html` 675-676 [2]
- `_fill_qc_table` 678-690 [2]
- `_on_qc_row_selected` 692-708 [2]
- `_set_qc_choice` 710-724 [2]
- `_apply_mode_ui` 726-802 [2]
- `_switch_mode` 804-822 [2]
- `_populate_fields_from_config` 824-829 [2]
- `_populate_sources` 831-853 [2]
- `_sync_config_from_fields` 855-882 [2]
- `_on_config_edited` 884-889 [2]
- `refresh_preflight` 891-959 [2]
- `_refresh_cli_strip` 961-971 [2]
- `_copy_cli_to_clipboard` 973-975 [2]
- `_log` 977-978 [2]
- `_open_config_dialog` 980-990 [2]
- `_save_config_dialog` 992-1003 [2]
- `_init_config_dialog` 1005-1018 [3]
- `_start_worker` 1020-1030 [3]
- `_set_action_buttons_enabled` 1032-1045 [3]
- `_run_pipeline_async` 1047-1076 [3]
- `_run_validate_async` 1078-1083 [3]
- `_run_promote_all_async` 1085-1109 [3]
- `_run_export_html_async` 1111-1121 [3]
- `_on_worker_success` 1123-1191 [3]
- `_on_worker_error` 1193-1199 [3]
- `_update_badges_and_table` 1201-1220 [3]
- `_set_bucket_filter` 1222-1226 [3]
- `_apply_table_filter` 1236-1312 [3]
- `_selected_decision` 1314-1318 [3]
- `_on_row_selected` 1320-1391 [3]
- `_set_preview_zoom` 1393-1395 [3]
- `_approve_selected_item` 1397-1408 [3]
- `_reject_selected_item` 1410-1423 [3]
- `_add_override_for_selected` 1425-1460 [3]
