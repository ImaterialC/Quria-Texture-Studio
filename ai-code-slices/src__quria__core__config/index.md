# `src/quria/core/config.py` — 858L | 34.3 KB | `python_ast` (valid) | Base: `f508ede` | sha256-lf:6a2dceb8dc8f
> Cite original lines (`orig_line = slice_start + local_line - 1`).

## Context
- **Imports:** `__future__`, `importlib`, `json`, `os`, `re`, `dataclasses`, `pathlib`, `typing`, `quria`; 1 deferred
- **Classes (10):**
  - `SourceSpec` L25-42 [1]
  - `SourcesConfig` L45-64 [1]
  - `OutputsConfig` L67-77 [1]
  - `PipelineOptions` L80-92 [1]
  - `KyoukaSyncConfig` L95-114 [1]
  - `GitHubTLConfig` L117-153 [1]
  - `SerifOcrConfig` L156-175 [1]
  - (+3 more)

## Slices

| # | Slice | Orig Lines | KB | Span |
|---:|---|---:|---:|---|
| 1 | [`01_L1-424.py.txt`](01_L1-424.py.txt) | 1-424 | 15.8 | module: `normalized_prefer`..`_parse_source_spec` (31) |
| 2 | [`02_L425-858.py.txt`](02_L425-858.py.txt) | 425-858 | 18.5 | module: `config_from_dict`..`run_preflight` (10) |

## Symbols

### `module`
- `_parse_source_spec` 410-422 [1]
- `config_from_dict` 425-487 [2]
- `load_config` 490-500 [2]
- `config_to_dict` 503-505 [2]
- `save_config` 508-517 [2]
- `read_packaged_default` 520-526 [2]
- `init_default_config` 529-564 [2]
- `_check_source_item` 567-613 [2]
- `discover_jp_textures` 616-645 [2]
- `check_jp_texture_matches` 648-676 [2]
- `run_preflight` 679-858 [2]

### `class SourceSpec` (25-42) [1]
- `normalized_prefer` 33-35 [1]
- `resolved_local_path` 37-42 [1]

### `class SourcesConfig` (45-64) [1]

### `class OutputsConfig` (67-77) [1]

### `class PipelineOptions` (80-92) [1]

### `class KyoukaSyncConfig` (95-114) [1]
- `parse` 103-114 [1]

### `class GitHubTLConfig` (117-153) [1]
- `parse` 128-134 [1]
- `validate` 136-153 [1]

### `class SerifOcrConfig` (156-175) [1]
- `parse` 164-175 [1]

### `class QuriaConfig` (178-365) [1]
- prop `serif_dictionary_path` 193-198 [1]
- prop `base_dir` 200-204 [1]
- `resolve_path` 206-211 [1]
- `normalize_shared_roots` 213-227 [1]
- `jp_source_for` 229-234 [1]
- prop `global_name_reference_path` 236-259 [1]
- `_resolve_serif_reference_dir` 261-272 [1]
- prop `global_serif_reference_path` 274-279 [1]
- prop `has_crunchyroll_serif_reference` 281-290 [1]
- `reference_audit_for` 292-314 [1]
- prop `reference_audit` 316-318 [1]
- prop `active_en_path` 320-322 [1]
- `active_en_path_for` 324-326 [1]
- prop `work_path` 328-330 [1]
- `work_path_for` 332-339 [1]
- prop `name_overrides_path` 341-343 [1]
- prop `serif_overrides_path` 345-347 [1]
- prop `font_file_path` 349-351 [1]
- prop `serif_font_file_path` 353-356 [1]
- prop `serif_qc_samples_path` 358-360 [1]
- `to_dict` 362-365 [1]

### `class PreflightItem` (368-377) [1]

### `class PreflightReport` (380-407) [1]
- prop `ok` 386-392 [1]
- prop `missing_required` 394-400 [1]
- `summary_lines` 402-407 [1]
