# `src/quria/core/typography.py` — 1145L | 42.8 KB | `python_ast` (valid) | Base: `f508ede` | sha256-lf:757eb5fcfc52
> Cite original lines (`orig_line = slice_start + local_line - 1`).

## Context
- **Imports:** `__future__`, `dataclasses`, `functools`, `pathlib`, `struct`, `sys`, `typing`, `unicodedata`, `quria`, `PIL`
- **Classes:** `FontSpec` L32-44 [1]

## Slices

| # | Slice | Orig Lines | KB | Span |
|---:|---|---:|---:|---|
| 1 | [`01_L1-573.py.txt`](01_L1-573.py.txt) | 1-573 | 22.0 | module: `label`..`render_text_mask_with_fallback` (10) |
| 2 | [`02_L574-1145.py.txt`](02_L574-1145.py.txt) | 574-1145 | 20.8 | module: `draw_ui_text_with_fallback`..`render_draft_png` (10) |

## Symbols

### `module`
- `resolve_draft_font` 86-123 [1]
- `_load_font_cmap_codepoints` 126-217 [1]
- `_pil_probe_has_glyph` 220-233 [1]
- `font_has_glyph` 236-243 [1]
- `resolve_symbol_fallback_fonts` 246-309 [1]
- `_is_visible_glyph_char` 312-315 [1]
- `find_missing_glyphs` 318-339 [1]
- `_solve_fallback_font_size` 342-356 [1]
- `render_text_mask_with_fallback` 359-571 [1]
  - `_get_pil` 446-450 [1]
  - `_expand_bounds` 460-469 [1]
- `draw_ui_text_with_fallback` 574-633 [2]
- `_apply_edge_feather` 636-669 [2]
  - `_ramp` 640-646 [2]
- `_interpolate_gradient_color` 672-692 [2]
- `_make_vertical_gradient_rgb` 695-710 [2]
- `_composite_centered_x` 713-722 [2]
- `_render_mask_styled_line` 725-786 [2]
- `_solve_font_size_for_cap_height` 789-800 [2]
- `_measure_line1` 803-865 [2]
- `_measure_line2` 868-887 [2]
- `render_draft_png` 890-1145 [2]
  - `_place_line2` 967-983 [2]

### `class FontSpec` (32-44) [1]
- prop `label` 40-44 [1]
