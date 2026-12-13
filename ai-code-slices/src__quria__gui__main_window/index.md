# `src/quria/gui/main_window.py` — 1205L | 54.7 KB | `python_ast` (valid) | Base: `353c252` | sha256-lf:ded27607ad63
> Cite original lines (`orig_line = slice_start + local_line - 1`). Cross-slice: `QuriaMainWindow` [1-3]

## Context
- **Imports:** `__future__`, `sys`, `collections`, `copy`, `pathlib`, `typing`, `PySide6`, `quria`
- **Classes:** `QuriaMainWindow(QMainWindow)` L64-1197 [1-3]

## Slices

| # | Slice | Orig Lines | KB | Span |
|---:|---|---:|---:|---|
| 1 | [`01_L1-468.py.txt`](01_L1-468.py.txt) | 1-468 | 20.4 | QuriaMainWindow: `__init__`..`_build_name_workspace` (4) |
| 2 | [`02_L469-833.py.txt`](02_L469-833.py.txt) | 469-833 | 17.4 | QuriaMainWindow: `_build_qc_workspace`..`_log` (19) |
| 3 | [`03_L834-1205.py.txt`](03_L834-1205.py.txt) | 834-1205 | 16.8 | QuriaMainWindow: `_open_config_dialog`..`launch_gui` (21) |

## Symbols

### `module`
- `launch_gui` 1200-1205 [3]

### `class QuriaMainWindow` (64-1197) [1-3]
- `__init__` 67-97 [1]
- `_build_ui` 99-295 [1]
- `_toggle_sources_drawer` 297-305 [1]
- `_build_name_workspace` 307-467 [1]
- `_build_qc_workspace` 469-544 [2]
- `_run_quality_control_all` 546-549 [2]
- `_open_qc_history` 551-556 [2]
- `_generate_qc_async` 558-584 [2]
- `_open_report` 586-591 [2]
- `_show_report_dialog` 593-604 [2]
- `_open_qc_html` 606-607 [2]
- `_fill_qc_table` 609-621 [2]
- `_on_qc_row_selected` 623-639 [2]
- `_set_qc_choice` 641-655 [2]
- `_build_serif_workspace` 657-694 [2]
- `_switch_mode` 696-707 [2]
- `_populate_fields_from_config` 709-728 [2]
- `_sync_config_from_fields` 730-750 [2]
- `_on_config_edited` 752-755 [2]
- `refresh_preflight` 757-813 [2]
- `_refresh_cli_strip` 815-825 [2]
- `_copy_cli_to_clipboard` 827-829 [2]
- `_log` 831-832 [2]
- `_open_config_dialog` 834-844 [3]
- `_save_config_dialog` 846-857 [3]
- `_init_config_dialog` 859-873 [3]
- `_start_worker` 875-885 [3]
- `_set_action_buttons_enabled` 887-900 [3]
- `_run_pipeline_async` 902-930 [3]
- `_run_validate_async` 932-937 [3]
- `_run_promote_all_async` 939-955 [3]
- `_run_export_html_async` 957-967 [3]
- `_on_worker_success` 969-1025 [3]
- `_on_worker_error` 1027-1033 [3]
- `_update_badges_and_table` 1035-1048 [3]
- `_set_bucket_filter` 1050-1054 [3]
- `_apply_table_filter` 1056-1097 [3]
- `_selected_decision` 1099-1103 [3]
- `_on_row_selected` 1105-1146 [3]
- `_set_preview_zoom` 1148-1150 [3]
- `_approve_selected_item` 1152-1163 [3]
- `_reject_selected_item` 1165-1178 [3]
- `_add_override_for_selected` 1180-1197 [3]
