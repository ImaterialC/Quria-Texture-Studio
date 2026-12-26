"""Read-only Crunchyroll/Global vs freshly rendered Quria Serif QC.

All generated assets, contact sheets, and review choices live under
`_work/quria_serif/reports/QC/`. Active provenance folders (`Global/`,
`Crunchyroll/`, `Manual/`, `Re_Color/`, `Re_Image/`) remain strictly untouched.
"""

from __future__ import annotations

import csv
import html
import json
import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence

from quria import APP_BRANDING, __version__
from quria.core.config import QuriaConfig, discover_jp_textures, read_packaged_default
from quria.core.database import detect_known_collab_names, load_master_db
from quria.core.gallery import _load_ui_font, _make_checkerboard, _rel_url, encode_png_data_uri
from quria.core.guards import ProtectedFolderGuard, ProtectedPathError, sha256_file
from quria.core.name_resolver import NameResolver, contains_japanese_script
from quria.core.recolor import PIL_AVAILABLE, read_png_dimensions
from quria.core import typography
from quria.modules.name.identity import make_identity_resolver
from quria.modules.name.qc import measure_qc_pair
from quria.modules.serif import layout as serif_layout
from quria.modules.serif.assets import (
    CHARA_SERIF_RE,
    ORGANIZED,
    external_references,
    format_variant_key,
    parse_serif_filename,
    scan_en_serif_tree,
    serif_override_key,
    variant_display_label,
)
from quria.modules.serif.dimensions import read_rgba, suspected_two_line
from quria.modules.serif.layout import SerifFitError, render_serif_png, resolve_serif_font
from quria.modules.serif.text_resolver import SerifTextResolver, normalize_multiline_text

if PIL_AVAILABLE:
    from PIL import Image, ImageDraw


ENTRY_PAIRED = "PAIRED_OFFICIAL"
ENTRY_SYNTHETIC = "SYNTHETIC_PROBE"
ENTRY_UNPAIRED = "UNPAIRED_OFFICIAL"
CHOICES = ("KEEP", "PROPOSE_QURIA")

SERIF_QC_FIELDS = (
    "qc_key",
    "entry_kind",
    "unit_id",
    "variant",
    "variant_label",
    "filename",
    "character",
    "target_style",
    "dimensions",
    "reference_dimensions",
    "text_source",
    "en_text",
    "jp_text",
    "jp_path",
    "jp_snapshot",
    "reference_path",
    "reference_origin",
    "reference_snapshot",
    "active_en_path",
    "candidate_path",
    "status",
    "selection",
    "run_id",
    "reference_sha256",
    "candidate_sha256",
    "font_path",
    "font_size",
    "scale_x",
    "height_ratio",
    "ink_fill_pct",
    "ref_ink_fill_pct",
    "jp_ink_fill_pct",
    "fallback_fonts",
    "fallback_glyphs",
    "missing_glyphs",
    "alpha_iou_pct",
    "pixel_mae_pct",
    "reference_bounds",
    "candidate_bounds",
    "metrics_note",
)


@dataclass(frozen=True)
class _SampleSpec:
    qc_key: str
    ident: Optional[tuple[int, str]]
    character: str
    width: int
    height: int
    en_text: str
    jp_text: str
    source_label: str


def _serif_qc_root(config: QuriaConfig) -> Path:
    """Resolve isolated Serif QC root and verify zero overlap with active/source folders."""
    work_dir = config.work_path_for("serif").resolve()
    active = config.active_en_path_for("serif")
    external = config.global_serif_reference_path
    jp = config.jp_source_for("serif").resolved_local_path(config.base_dir)

    def _overlaps(left: Optional[Path], right: Optional[Path]) -> bool:
        if left is None or right is None:
            return False
        lr, rr = left.resolve(), right.resolve()
        return lr == rr or lr in rr.parents or rr in lr.parents

    for root in (active, external, jp):
        if _overlaps(root, work_dir):
            raise ProtectedPathError(f"Serif QC work directory overlaps protected/input path: {root}")
    if _overlaps(active, external):
        raise ProtectedPathError("External Serif references must be separate from active EN.")

    qc_root = (work_dir / "reports" / "QC").resolve()
    if active is not None:
        for folder in (
            config.outputs.global_subdir,
            "Crunchyroll",
            config.outputs.manual_subdir,
            config.outputs.recolor_subdir,
            config.outputs.reimage_subdir,
        ):
            protected = (active / folder).resolve()
            if qc_root == protected or protected in qc_root.parents:
                raise ProtectedPathError(f"Serif QC output must not be inside protected folder: {protected}")
    return qc_root


def _read_serif_choices(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    with path.open("r", newline="", encoding="utf-8-sig") as stream:
        out: dict[str, str] = {}
        for row in csv.DictReader(stream):
            key = (row.get("qc_key") or row.get("texture_id") or "").strip()
            sel = (row.get("selection") or "").strip()
            if key and sel in CHOICES:
                out[key] = sel
        return out


def _image_source(path: Path, html_path: Path, embed_images: bool) -> str:
    if embed_images:
        return encode_png_data_uri(path)
    return _rel_url(path, html_path.parent)


def _measure_ink_fill_pct(path: Optional[Path]) -> str:
    """Measure opaque (>=128 alpha) pixel density inside the visible (>8 alpha) ink bounding box."""
    if path is None or not path.is_file() or not PIL_AVAILABLE:
        return ""
    with Image.open(path) as im:
        alpha = im.convert("RGBA").getchannel("A")
        vis = alpha.point(lambda a: 255 if a > 8 else 0).getbbox()
        if not vis:
            return "0.0"
        crop = alpha.crop(vis)
        area = max(1, crop.width * crop.height)
        solid = sum(1 for val in crop.tobytes() if val >= 128)
        return f"{100.0 * solid / area:.1f}"


def _parse_qc_token(raw: str) -> tuple[Optional[int], Optional[str], str]:
    """Parse `--ids` token into (unit_id, variant_or_none, raw_lower)."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return None, None, ""
    if cleaned.lower().startswith("chara_serif_"):
        fname = cleaned if cleaned.lower().endswith(".png") else f"{cleaned}.png"
        parsed = parse_serif_filename(fname)
        if parsed is not None:
            return parsed[0], format_variant_key(parsed[1]), cleaned.casefold()
    m_full = re.fullmatch(r"(\d+)_(base|\d{1,2})", cleaned, re.IGNORECASE)
    if m_full:
        uid = int(m_full.group(1))
        raw_var = m_full.group(2)
        var = "base" if raw_var.lower() == "base" else format_variant_key(int(raw_var))
        return uid, var, cleaned.casefold()
    if cleaned.isdigit():
        return int(cleaned), None, cleaned.casefold()
    return None, None, cleaned.casefold()


def parse_serif_qc_filters(raw_ids: str | Iterable[str] | None) -> list[str]:
    if raw_ids is None:
        return []
    if isinstance(raw_ids, str):
        tokens = [t.strip() for t in re.split(r"[\s,;]+", raw_ids.strip()) if t.strip()]
    else:
        tokens = []
        for item in raw_ids:
            tokens.extend(t.strip() for t in re.split(r"[\s,;]+", str(item).strip()) if t.strip())
    return tokens


def _matches_qc_filter(
    tokens: list[str],
    *,
    qc_key: str,
    ident: Optional[tuple[int, str]],
    filename: str,
) -> bool:
    if not tokens:
        return True
    key_cf = qc_key.casefold()
    fname_cf = filename.casefold()
    for tok in tokens:
        uid, var, tok_cf = _parse_qc_token(tok)
        if tok_cf == key_cf or (fname_cf and tok_cf == fname_cf):
            return True
        if ident is not None and uid is not None and ident[0] == uid:
            if var is None or ident[1] == var:
                return True
    return False


def _load_qc_samples_from_payload(
    payload: Any,
    *,
    source_label: str,
) -> tuple[dict[tuple[int, str], _SampleSpec], list[_SampleSpec]]:
    real_map: dict[tuple[int, str], _SampleSpec] = {}
    probes: list[_SampleSpec] = []

    def _ingest_item(item: dict[str, Any], default_key: str = "") -> None:
        en_text = normalize_multiline_text(str(item.get("en_text") or item.get("en") or ""))
        jp_text = normalize_multiline_text(str(item.get("jp_text") or item.get("jp") or ""))
        if not en_text or contains_japanese_script(en_text):
            return
        raw_id = str(item.get("sample_id") or item.get("qc_key") or item.get("filename") or default_key).strip()
        uid_val = item.get("unit_id")
        var_val = item.get("variant")
        ident: Optional[tuple[int, str]] = None
        if raw_id.lower().startswith("chara_serif_"):
            fname = raw_id if raw_id.lower().endswith(".png") else f"{raw_id}.png"
            parsed = parse_serif_filename(fname)
            if parsed is not None:
                ident = (parsed[0], format_variant_key(parsed[1]))
        elif uid_val is not None and str(uid_val).strip().isdigit():
            raw_v = str(var_val or "base").strip()
            var_norm = "base" if raw_v.lower() == "base" else format_variant_key(int(raw_v))
            ident = (int(str(uid_val).strip()), var_norm)
        else:
            parsed_uid, parsed_var, _ = _parse_qc_token(raw_id)
            if parsed_uid is not None:
                ident = (parsed_uid, parsed_var or "base")

        width = int(item.get("width") or 512)
        height = int(item.get("height") or 64)
        char_label = str(item.get("character") or item.get("character_en") or "").strip()
        if ident is not None:
            key = serif_override_key(*ident)
            real_map[ident] = _SampleSpec(
                qc_key=key,
                ident=ident,
                character=char_label,
                width=width,
                height=height,
                en_text=en_text,
                jp_text=jp_text,
                source_label=source_label,
            )
        elif raw_id:
            probes.append(
                _SampleSpec(
                    qc_key=raw_id,
                    ident=None,
                    character=char_label or raw_id,
                    width=width,
                    height=height,
                    en_text=en_text,
                    jp_text=jp_text,
                    source_label=source_label,
                )
            )

    if isinstance(payload, dict):
        for item in payload.get("synthetic_probes") or []:
            if isinstance(item, dict):
                _ingest_item(item)
        real_raw = payload.get("real_references") or payload.get("entries")
        if isinstance(real_raw, dict):
            for k, v in real_raw.items():
                if isinstance(v, str):
                    _ingest_item({"qc_key": str(k), "en_text": v}, default_key=str(k))
                elif isinstance(v, dict):
                    merged = dict(v)
                    merged.setdefault("qc_key", str(k))
                    _ingest_item(merged, default_key=str(k))
        elif isinstance(real_raw, list):
            for item in real_raw:
                if isinstance(item, dict):
                    _ingest_item(item)
    elif isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict):
                _ingest_item(item)
    return real_map, probes


def _load_qc_samples_file(path: Path, *, source_label: str) -> tuple[dict[tuple[int, str], _SampleSpec], list[_SampleSpec]]:
    if path.suffix.lower() == ".json":
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        return _load_qc_samples_from_payload(payload, source_label=source_label)

    delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
    real_map: dict[tuple[int, str], _SampleSpec] = {}
    probes: list[_SampleSpec] = []
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, delimiter=delimiter):
            if not row:
                continue
            norm = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
            dims_raw = norm.get("dimensions") or norm.get("en_dimensions") or ""
            w, h = 512, 64
            if "x" in dims_raw.lower():
                parts = dims_raw.lower().split("x", 1)
                if parts[0].isdigit() and parts[1].isdigit():
                    w, h = int(parts[0]), int(parts[1])
            item = {
                "sample_id": norm.get("sample_id") or norm.get("qc_key") or norm.get("filename") or "",
                "filename": norm.get("filename") or "",
                "unit_id": norm.get("unit_id") or "",
                "variant": norm.get("variant") or "base",
                "character": norm.get("character") or norm.get("character_en") or "",
                "en_text": norm.get("en_text") or norm.get("target_text_en") or norm.get("en") or "",
                "jp_text": norm.get("jp_text") or norm.get("source_text_jp") or norm.get("jp") or "",
                "width": int(norm["width"]) if (norm.get("width") or "").isdigit() else w,
                "height": int(norm["height"]) if (norm.get("height") or "").isdigit() else h,
            }
            r_map, p_list = _load_qc_samples_from_payload([item], source_label=source_label)
            real_map.update(r_map)
            probes.extend(p_list)
    return real_map, probes


def _collect_official_serif_references(
    config: QuriaConfig,
) -> tuple[dict[tuple[int, str], tuple[Path, str, tuple[int, int]]], dict[tuple[int, str], Path], dict[str, str]]:
    """Collect read-only official Serif references in priority: External > Crunchyroll/ > Global/."""
    refs: dict[tuple[int, str], tuple[Path, str, tuple[int, int]]] = {}
    active_paths: dict[tuple[int, str], Path] = {}
    preferred_folders: dict[str, str] = {}

    en_dir = config.active_en_path_for("serif")
    if en_dir is not None and en_dir.is_dir():
        active_by_key, _, preferred_folders = scan_en_serif_tree(
            en_root=en_dir,
            global_subdir=config.outputs.global_subdir,
            manual_subdir=config.outputs.manual_subdir,
            recolor_subdir=config.outputs.recolor_subdir,
            refit_subdir=config.outputs.refit_subdir,
            reimage_subdir=config.outputs.reimage_subdir,
            excluded_release_dirs=config.options.excluded_release_dirs,
            include_excluded=config.options.include_excluded_dirs,
        )
        for ident, assets in active_by_key.items():
            org = next((a for a in assets if a.provenance in ORGANIZED), None)
            if org is not None:
                active_paths[ident] = org.path
            crunchy = [a for a in assets if a.provenance == "Crunchyroll"]
            if crunchy:
                refs[ident] = (crunchy[0].path, "REPO_CRUNCHYROLL_FALLBACK", (crunchy[0].width, crunchy[0].height))
            else:
                glob = [a for a in assets if a.provenance == "Global"]
                if glob:
                    refs[ident] = (glob[0].path, "REPO_GLOBAL_FALLBACK", (glob[0].width, glob[0].height))

    ext_root = config.global_serif_reference_path
    if ext_root is not None and ext_root.is_dir():
        for ident, paths in external_references(ext_root).items():
            if paths:
                w, h = read_png_dimensions(paths[0])
                refs[ident] = (paths[0], "EXTERNAL_GLOBAL", (w, h))

    return refs, active_paths, preferred_folders


def write_serif_qc_contact_sheets(
    rows: list[dict[str, str]],
    sheets_dir: Path,
    *,
    cards_per_sheet: int = 6,
) -> list[Path]:
    """Write 1-column 1:1 native-resolution stacked checkerboard PNG contact sheets."""
    if not PIL_AVAILABLE:
        raise RuntimeError("Pillow is required to build Serif QC contact sheets.")

    sheets_dir.mkdir(parents=True, exist_ok=True)
    rendered_rows = [
        r for r in rows
        if r.get("candidate_path") and Path(r["candidate_path"]).is_file()
    ]
    if not rendered_rows:
        return []

    slot_w = 1024
    outer = 18
    gap = 14
    card_w = slot_w + 24
    title_font = _load_ui_font(15)
    detail_font = _load_ui_font(12)
    label_font = _load_ui_font(11)
    outputs: list[Path] = []

    def _card_strips(row: dict[str, str]) -> list[tuple[str, Path]]:
        strips: list[tuple[str, Path]] = []
        jp_p = Path(row["jp_snapshot"]) if row.get("jp_snapshot") else None
        if jp_p is not None and jp_p.is_file():
            strips.append(("JP Datamine", jp_p))
        if row.get("entry_kind") == ENTRY_PAIRED:
            ref_p = Path(row["reference_snapshot"]) if row.get("reference_snapshot") else None
            if ref_p is not None and ref_p.is_file():
                strips.append((f"Official EN ({row.get('reference_origin', '')})", ref_p))
        cand_p = Path(row["candidate_path"])
        strips.append(("Quria Candidate", cand_p))
        return strips

    def _render_native_strip(path: Path) -> Image.Image:
        with Image.open(path) as im:
            rgba = im.convert("RGBA")
        # Keep 512x64 and 1024x64 strictly 1:1 native pixels; scale down only if oversized.
        if rgba.width > slot_w or rgba.height > 96:
            rgba.thumbnail((slot_w, 96), Image.Resampling.LANCZOS)
        slot_h = max(64, rgba.height)
        board = _make_checkerboard((slot_w, slot_h))
        dx = (slot_w - rgba.width) // 2
        dy = (slot_h - rgba.height) // 2
        board.alpha_composite(rgba, (dx, dy))
        return board.convert("RGB")

    for page_idx, start in enumerate(range(0, len(rendered_rows), cards_per_sheet), start=1):
        page_rows = rendered_rows[start : start + cards_per_sheet]
        prepared: list[tuple[dict[str, str], list[tuple[str, Image.Image]]]] = []
        total_h = outer * 2 + max(0, len(page_rows) - 1) * gap
        for row in page_rows:
            rendered_strips = [(lbl, _render_native_strip(p)) for lbl, p in _card_strips(row)]
            card_h = 62 + sum(18 + img.height + 8 for _, img in rendered_strips)
            prepared.append((row, rendered_strips))
            total_h += card_h

        sheet = Image.new("RGB", (outer * 2 + card_w, total_h), (21, 26, 36))
        draw = ImageDraw.Draw(sheet)
        cur_y = outer

        for row, strips in prepared:
            card_h = 62 + sum(18 + img.height + 8 for _, img in strips)
            draw.rounded_rectangle(
                (outer, cur_y, outer + card_w, cur_y + card_h),
                radius=10,
                fill=(30, 37, 50),
                outline=(74, 86, 108),
                width=1,
            )
            squash_pct = f"{float(row.get('scale_x') or 1.0) * 100:.1f}%"
            height_pct = f"{float(row.get('height_ratio') or 1.0) * 100:.1f}%"
            fb_text = row.get("fallback_fonts") or "none"
            miss_text = row.get("missing_glyphs") or "0"
            title = (
                f"[{row['entry_kind']}] {row['qc_key']} | {row.get('character') or 'Serif'} | "
                f"{row['dimensions']} | Squash {squash_pct} | Height {height_pct} | "
                f"Ink {row.get('ink_fill_pct', '-')}% | FB: {fb_text} | Missing: {miss_text}"
            )
            en_line = row.get("en_text") or ""
            typography.draw_ui_text_with_fallback(
                sheet, draw, (outer + 12, cur_y + 10), title[:140], title_font, (244, 200, 106), max_width=slot_w
            )
            typography.draw_ui_text_with_fallback(
                sheet, draw, (outer + 12, cur_y + 32), en_line[:145], detail_font, (219, 228, 240), max_width=slot_w
            )

            strip_y = cur_y + 56
            for lbl, img in strips:
                draw.text((outer + 12, strip_y), lbl[:80], font=label_font, fill=(185, 197, 213))
                sheet.paste(img, (outer + 12, strip_y + 16))
                draw.rectangle(
                    (outer + 12, strip_y + 16, outer + 12 + img.width - 1, strip_y + 16 + img.height - 1),
                    outline=(96, 110, 134),
                    width=1,
                )
                strip_y += 16 + img.height + 10
            cur_y += card_h + gap

        out_path = sheets_dir / f"serif_qc_sheet_{page_idx:03d}.png"
        sheet.save(out_path, format="PNG", optimize=True)
        outputs.append(out_path)

    return outputs


def render_serif_qc_html(
    rows: list[dict[str, str]],
    gallery_path: Path,
    *,
    embed_images: bool = False,
    choices: Optional[dict[str, str]] = None,
    sheet_paths: Optional[list[Path]] = None,
) -> Path:
    """Build a compact, filterable stacked Serif QC comparison report."""
    choices = choices or {}
    cards: list[str] = []

    for row in rows:
        qc_key = row["qc_key"]
        entry_kind = row["entry_kind"]
        status = row["status"]
        selection = choices.get(qc_key, row.get("selection", "KEEP"))
        squash_f = float(row.get("scale_x") or 1.0)
        height_f = float(row.get("height_ratio") or 1.0)
        has_fb = bool((row.get("fallback_fonts") or "").strip())
        has_missing = bool((row.get("missing_glyphs") or "").strip())
        search = (
            f"{qc_key} {entry_kind} {row.get('filename', '')} {row.get('character', '')} "
            f"{row.get('en_text', '')} {row.get('jp_text', '')} {row.get('text_source', '')} {status}"
        ).lower()

        jp_p = Path(row["jp_snapshot"]) if row.get("jp_snapshot") else None
        ref_p = Path(row["reference_snapshot"]) if row.get("reference_snapshot") else None
        cand_p = Path(row["candidate_path"]) if row.get("candidate_path") else None

        jp_src = _image_source(jp_p, gallery_path, embed_images) if jp_p and jp_p.is_file() else ""
        ref_src = _image_source(ref_p, gallery_path, embed_images) if ref_p and ref_p.is_file() else ""
        cand_src = _image_source(cand_p, gallery_path, embed_images) if cand_p and cand_p.is_file() else ""

        strips_html = ""
        if jp_src:
            strips_html += (
                '<section><h3>JP Datamine</h3>'
                f'<div class="image"><img src="{html.escape(jp_src, quote=True)}" alt="JP Datamine" loading="lazy"></div></section>'
            )
        if entry_kind == ENTRY_PAIRED and ref_src:
            origin = row.get("reference_origin", "")
            ref_lbl = f"Official EN ({origin}) — {row.get('reference_dimensions', '')}"
            strips_html += (
                f'<section><h3>{html.escape(ref_lbl)}</h3>'
                f'<div class="image"><img src="{html.escape(ref_src, quote=True)}" alt="Official EN" loading="lazy"></div></section>'
            )
        cand_img = (
            f'<img src="{html.escape(cand_src, quote=True)}" alt="Quria candidate" loading="lazy">'
            if cand_src
            else f'<p class="empty">Not generated: {html.escape(status)}</p>'
        )
        strips_html += f'<section><h3>Quria Synthetic Candidate ({html.escape(row.get("dimensions", ""))})</h3><div class="image">{cand_img}</div></section>'

        metrics_parts = [
            f"Squash: <strong>{squash_f * 100:.1f}%</strong>",
            f"Height: <strong>{height_f * 100:.1f}%</strong>",
            f"Size px: <strong>{html.escape(row.get('font_size') or '-')}</strong>",
            f"Candidate Ink: <strong>{html.escape(row.get('ink_fill_pct') or '-')}%</strong>",
        ]
        if row.get("ref_ink_fill_pct"):
            metrics_parts.append(f"Official Ink: <strong>{html.escape(row['ref_ink_fill_pct'])}%</strong>")
        if row.get("jp_ink_fill_pct"):
            metrics_parts.append(f"JP Ink: <strong>{html.escape(row['jp_ink_fill_pct'])}%</strong>")
        if row.get("alpha_iou_pct"):
            metrics_parts.append(f"Alpha IoU: <strong>{html.escape(row['alpha_iou_pct'])}%</strong>")
            metrics_parts.append(f"Pixel MAE: <strong>{html.escape(row['pixel_mae_pct'])}%</strong>")
        elif row.get("metrics_note"):
            metrics_parts.append(f"Note: <code>{html.escape(row['metrics_note'])}</code>")
        if has_fb:
            metrics_parts.append(
                f"Fallback: <code>{html.escape(row['fallback_fonts'])}</code> ({html.escape(row.get('fallback_glyphs', ''))})"
            )
        if has_missing:
            metrics_parts.append(f'<span class="warn">Missing glyphs: {html.escape(row["missing_glyphs"])}</span>')

        disabled = " disabled" if not cand_src else ""
        var_desc = f" ({row['variant_label']})" if row.get("variant_label") else ""
        cards.append(
            f'<article class="card" data-key="{html.escape(qc_key, quote=True)}" '
            f'data-filename="{html.escape(row.get("filename", ""), quote=True)}" '
            f'data-kind="{html.escape(entry_kind, quote=True)}" '
            f'data-fb="{1 if has_fb else 0}" data-squashed="{1 if squash_f < 0.70 else 0}" '
            f'data-missing="{1 if has_missing else 0}" data-search="{html.escape(search, quote=True)}">'
            f'<div class="card-header"><div><span class="pill {html.escape(entry_kind)}">{html.escape(entry_kind)}</span> '
            f'<strong>{html.escape(qc_key)}</strong> — {html.escape(row.get("character") or "Serif")}{html.escape(var_desc)}</div>'
            f'<span class="status">{html.escape(status)}</span></div>'
            f'<div class="meta">EN: <code>{html.escape(row.get("en_text") or "(missing)")}</code>'
            f' • Source: <code>{html.escape(row.get("text_source") or "unmapped")}</code></div>'
            f'<div class="stack">{strips_html}</div>'
            f'<p class="metrics">{" | ".join(metrics_parts)}</p>'
            f'<div class="decision"><label>Decision: <select data-choice="{html.escape(qc_key, quote=True)}"{disabled}>'
            f'<option value="KEEP"{" selected" if selection == "KEEP" else ""}>Keep official</option>'
            f'<option value="PROPOSE_QURIA"{" selected" if selection == "PROPOSE_QURIA" else ""}>Propose Quria replacement</option>'
            f'</select></label><small>Review only; active provenance folders untouched.</small></div></article>'
        )

    sheets_links = ""
    if sheet_paths:
        links = " ".join(
            f'<a href="{html.escape(_rel_url(p, gallery_path.parent), quote=True)}">{html.escape(p.name)}</a>'
            for p in sheet_paths
            if p.is_file()
        )
        if links:
            sheets_links = f'<p class="sheets">Contact sheets (1:1 native): {links}</p>'

    run_id = rows[0].get("run_id", "") if rows else ""
    run_info = f"<p>Benchmark run: <code>{html.escape(run_id)}</code></p>" if run_id else ""

    html_doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Quria Serif QC — Calibration &amp; Comparison</title>
<style>
:root{{color-scheme:dark;font-family:system-ui,Segoe UI,sans-serif;background:#121925;color:#edf2fc}}
body{{margin:0 auto;max-width:1360px;padding:22px}}
h1{{color:#f4d189;margin:0}}p{{color:#b5bfd0}}a{{color:#f4d189}}
.toolbar{{display:flex;gap:10px;flex-wrap:wrap;margin:16px 0;align-items:center}}
input,button,select{{background:#202b3c;color:#f0f4fb;border:1px solid #536079;border-radius:7px;padding:8px 10px}}
input{{width:min(420px,95%)}}button{{cursor:pointer}}button.active{{background:#493b20;border-color:#d4a756}}
#export{{background:#493b20;border-color:#92713c}}#count{{color:#f4d189;margin-left:auto}}
.cards{{display:grid;grid-template-columns:1fr;gap:16px}}
.card[hidden]{{display:none}}.card{{background:#1c2533;border:1px solid #35445e;border-radius:12px;padding:14px}}
.card-header{{display:flex;justify-content:space-between;gap:12px;align-items:center}}
.pill{{display:inline-block;padding:2px 7px;border-radius:5px;font-size:11px;font-weight:700}}
.PAIRED_OFFICIAL{{background:#14532d;color:#86efac}}.SYNTHETIC_PROBE{{background:#4c1d59;color:#f5b8db}}.UNPAIRED_OFFICIAL{{background:#7c2d12;color:#fdba74}}
.status{{font-size:12px;color:#f4d189}}.meta{{margin:8px 0 12px;color:#b9c5d7;font-size:13px}}
.meta code{{color:#eef4ff;background:#141b27;padding:2px 6px;border-radius:4px}}
.stack{{display:flex;flex-direction:column;gap:10px}}
h3{{font-size:12px;color:#e7c27f;margin:0 0 4px}}
.image{{min-height:64px;display:flex;align-items:center;justify-content:center;overflow-x:auto;padding:6px;border-radius:6px;
background-color:#202b38;background-image:linear-gradient(45deg,#364253 25%,transparent 25%),linear-gradient(-45deg,#364253 25%,transparent 25%),linear-gradient(45deg,transparent 75%,#364253 75%),linear-gradient(-45deg,transparent 75%,#364253 75%);background-size:20px 20px;background-position:0 0,0 10px,10px -10px,-10px 0}}
.image img{{max-width:100%;height:auto}}.metrics{{font-size:12px;margin:10px 0 6px}}.warn{{color:#fca5a5;font-weight:700}}
.decision{{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-top:8px}}
small{{color:#a9b5c8}}
</style></head><body>
<h1>Quria Serif QC</h1>
<p>Stacked calibration comparison: JP Datamine, Official Crunchyroll/Global EN (when paired), and Quria synthetic rendering. Non-destructive review only.</p>
{run_info}{sheets_links}
<div class="toolbar">
  <button type="button" class="flt active" data-flt="ALL">All</button>
  <button type="button" class="flt" data-flt="PAIRED_OFFICIAL">Paired Official</button>
  <button type="button" class="flt" data-flt="SYNTHETIC_PROBE">Synthetic Probes</button>
  <button type="button" class="flt" data-flt="FALLBACK">Fallback Used</button>
  <button type="button" class="flt" data-flt="SQUASH">Squashed &lt;70%</button>
  <button type="button" class="flt" data-flt="MISSING">Missing Glyphs</button>
  <input id="search" type="search" placeholder="Search key, unit ID, character, text, or status">
  <span id="count"></span>
  <button id="export" type="button">Download Serif QC selections CSV</button>
</div>
<div class="cards" id="cards">
{"".join(cards)}
</div>
<p>Generated by Quria v{html.escape(__version__)} — {html.escape(APP_BRANDING)}</p>
<script>
const cards=[...document.querySelectorAll(".card")];
const flts=[...document.querySelectorAll(".flt")];
const search=document.getElementById("search");
let mode="ALL";
function apply(){{
  const q=search.value.trim().toLowerCase();
  let shown=0;
  for(const c of cards){{
    let ok=!q||c.dataset.search.includes(q);
    if(mode==="PAIRED_OFFICIAL"||mode==="SYNTHETIC_PROBE")ok=ok&&c.dataset.kind===mode;
    else if(mode==="FALLBACK")ok=ok&&c.dataset.fb==="1";
    else if(mode==="SQUASH")ok=ok&&c.dataset.squashed==="1";
    else if(mode==="MISSING")ok=ok&&c.dataset.missing==="1";
    c.hidden=!ok;if(ok)shown++;
  }}
  document.getElementById("count").textContent=shown+" / "+cards.length+" shown";
}}
for(const b of flts){{b.addEventListener("click",()=>{{flts.forEach(x=>x.classList.remove("active"));b.classList.add("active");mode=b.dataset.flt;apply()}})}}
search.addEventListener("input",apply);apply();
document.getElementById("export").addEventListener("click",()=>{{
  const data=[["qc_key","filename","selection"],...cards.map(c=>[c.dataset.key,c.dataset.filename,c.querySelector("select").value])];
  const csv=data.map(r=>r.map(v=>'"'+String(v).replaceAll('"','""')+'"').join(",")).join("\\r\\n");
  const blob=new Blob([csv],{{type:"text/csv;charset=utf-8"}}),url=URL.createObjectURL(blob);
  const a=document.createElement("a");a.href=url;a.download="quria_serif_qc_selections.csv";a.click();URL.revokeObjectURL(url);
}});
</script></body></html>"""

    gallery_path.parent.mkdir(parents=True, exist_ok=True)
    gallery_path.write_text(html_doc, encoding="utf-8")
    return gallery_path


def build_serif_qc(
    config: QuriaConfig,
    resolved: dict[str, Optional[Path]],
    *,
    qc_ids: Optional[Sequence[str]] = None,
    qc_samples_path: Optional[Path] = None,
    include_builtin_samples: bool = True,
    include_unpaired: bool = False,
    generate_contact_sheets: bool = True,
    embed_images: bool = False,
) -> dict[str, Any]:
    """Build non-destructive Serif QC comparisons, relative HTML, and 1:1 contact sheets."""
    if not PIL_AVAILABLE:
        raise RuntimeError("Serif QC rendering requires Pillow.")

    qc_root = _serif_qc_root(config)
    en_dir = config.active_en_path_for("serif")
    guard: Optional[ProtectedFolderGuard] = None
    pre_snapshots: Optional[dict[str, dict[str, str]]] = None
    if en_dir is not None and en_dir.is_dir():
        guard = ProtectedFolderGuard(
            en_dir,
            global_subdir=config.outputs.global_subdir,
            manual_subdir=config.outputs.manual_subdir,
            readonly_fallback_subdirs=("Crunchyroll",),
        )
        pre_snapshots = guard.capture_protected_snapshots()

    manifest_path = qc_root / "qc_manifest.csv"
    gallery_path = qc_root / "qc.html"
    selection_path = qc_root / "selections.csv"
    template_path = qc_root / "unpaired_qc_template.csv"
    sheets_latest_dir = qc_root / "sheets"
    if guard is not None:
        for path in (qc_root, manifest_path, gallery_path, selection_path, template_path, sheets_latest_dir):
            guard.assert_run_writable(path)

    official_refs, active_paths, preferred_folders = _collect_official_serif_references(config)

    jp_index: dict[tuple[int, str], Path] = {}
    jp_dir = resolved.get("jp_dir")
    if jp_dir is not None and jp_dir.is_dir():
        for jp_path in discover_jp_textures(jp_dir, CHARA_SERIF_RE):
            parsed = parse_serif_filename(jp_path.name)
            if parsed is not None:
                jp_index[(parsed[0], format_variant_key(parsed[1]))] = jp_path

    db_records: dict[int, Any] = {}
    master_db = resolved.get("master_db")
    if master_db is not None and master_db.is_file():
        name_resolver = NameResolver(
            overrides_path=config.name_overrides_path,
            names_dict_path=resolved.get("name_dict"),
            unit_names_path=resolved.get("unit_names"),
        )
        db_records, _, _ = load_master_db(
            db_path=master_db,
            resolver=name_resolver,
            known_collab_names=detect_known_collab_names(master_db, set(), name_resolver),
            preferred_folder_map=preferred_folders,
            identity_fn=make_identity_resolver(name_resolver),
        )

    serif_resolver = SerifTextResolver(
        overrides_path=config.serif_overrides_path,
        dictionary_path=resolved.get("serif_dict"),
        character_text_dir=resolved.get("char_text_dir"),
    )

    builtin_real: dict[tuple[int, str], _SampleSpec] = {}
    builtin_probes: list[_SampleSpec] = []
    if include_builtin_samples:
        builtin_payload = json.loads(read_packaged_default("default_serif_qc_samples.json"))
        builtin_real, builtin_probes = _load_qc_samples_from_payload(
            builtin_payload, source_label="builtin_qc_sample"
        )

    custom_real: dict[tuple[int, str], _SampleSpec] = {}
    custom_probes: list[_SampleSpec] = []
    effective_samples = qc_samples_path or config.serif_qc_samples_path
    if effective_samples is not None:
        if not effective_samples.is_file():
            raise FileNotFoundError(f"Serif QC samples file not found: {effective_samples}")
        custom_real, custom_probes = _load_qc_samples_file(
            effective_samples, source_label="qc_samples"
        )

    tokens = parse_serif_qc_filters(qc_ids)

    def _resolve_real_en(ident: tuple[int, str]) -> tuple[str, str, str, str]:
        """Resolve EN/JP text across Tiers 1-4: overrides > qc_samples > dict/char_txt > builtin."""
        if ident in serif_resolver.override_entries:
            res = serif_resolver.resolve(*ident)
            if res.resolved:
                return res.en_text, res.jp_text, res.source, ""
        if ident in custom_real:
            sp = custom_real[ident]
            return sp.en_text, sp.jp_text, sp.source_label, sp.character
        res = serif_resolver.resolve(*ident)
        if res.resolved:
            return res.en_text, res.jp_text, res.source, ""
        if ident in builtin_real:
            sp = builtin_real[ident]
            return sp.en_text, sp.jp_text, sp.source_label, sp.character
        return "", res.jp_text, "", ""

    font = resolve_serif_font(config.serif_font_file_path)
    if font is None:
        raise FileNotFoundError(
            "No compatible Bold Serif font found for Serif QC (set sources.serif_font_path or sources.font_path)."
        )

    # Assemble candidate entries across PAIRED_OFFICIAL, SYNTHETIC_PROBE, and unpaired official templates.
    work_items: list[dict[str, Any]] = []
    unpaired_template_rows: list[dict[str, Any]] = []
    seen_idents: set[tuple[int, str]] = set()

    for ident in sorted(official_refs, key=lambda kv: (kv[0], 0 if kv[1] == "base" else 1, kv[1])):
        seen_idents.add(ident)
        ref_path, ref_origin, ref_dims = official_refs[ident]
        uid, var = ident
        key = serif_override_key(uid, var)
        fname = ref_path.name
        en_text, jp_text, txt_src, hint_char = _resolve_real_en(ident)
        rec = db_records.get(uid // 100)
        char_name = (rec.unit_name if rec and rec.unit_name else "") or hint_char or f"Unit {uid}"
        jp_path = jp_index.get(ident)

        if en_text:
            if _matches_qc_filter(tokens, qc_key=key, ident=ident, filename=fname):
                work_items.append({
                    "qc_key": key,
                    "entry_kind": ENTRY_PAIRED,
                    "ident": ident,
                    "filename": fname,
                    "character": char_name,
                    "en_text": en_text,
                    "jp_text": jp_text,
                    "text_source": txt_src,
                    "ref_path": ref_path,
                    "ref_origin": ref_origin,
                    "ref_dims": ref_dims,
                    "jp_path": jp_path,
                })
        else:
            jp_dims_str = ""
            if jp_path is not None and jp_path.is_file():
                jw, jh = read_png_dimensions(jp_path)
                jp_dims_str = f"{jw}x{jh}"
            two_line = suspected_two_line(read_rgba(ref_path).getchannel("A"))
            en_dim_str = f"{ref_dims[0]}x{ref_dims[1]}"
            unpaired_template_rows.append({
                "filename": fname,
                "unit_id": uid,
                "variant": var,
                "reference_origin": ref_origin,
                "en_dimensions": en_dim_str,
                "jp_dimensions": jp_dims_str,
                "suspected_two_line": two_line,
                "en_text": "",
                "jp_text": jp_text,
                "_sort": (
                    1 if two_line else 0,
                    0 if en_dim_str == "512x64" else (1 if en_dim_str == "1024x64" else 2),
                    uid,
                    0 if var == "base" else 1,
                    var,
                ),
            })
            if include_unpaired and _matches_qc_filter(tokens, qc_key=key, ident=ident, filename=fname):
                work_items.append({
                    "qc_key": key,
                    "entry_kind": ENTRY_UNPAIRED,
                    "ident": ident,
                    "filename": fname,
                    "character": char_name,
                    "en_text": "",
                    "jp_text": jp_text,
                    "text_source": "unmapped",
                    "ref_path": ref_path,
                    "ref_origin": ref_origin,
                    "ref_dims": ref_dims,
                    "jp_path": jp_path,
                })

    # Synthetic ID-backed entries (overrides, custom samples, or dictionary entries matched by --ids / small dict)
    extra_idents: set[tuple[int, str]] = set()
    extra_idents.update(serif_resolver.override_entries.keys())
    extra_idents.update(custom_real.keys())
    extra_idents.update(builtin_real.keys())
    if tokens or len(serif_resolver.dict_entries) <= 25:
        extra_idents.update(serif_resolver.dict_entries.keys())

    for ident in sorted(extra_idents - seen_idents, key=lambda kv: (kv[0], 0 if kv[1] == "base" else 1, kv[1])):
        uid, var = ident
        key = serif_override_key(uid, var)
        fname = f"chara_serif_{key}.png"
        if not _matches_qc_filter(tokens, qc_key=key, ident=ident, filename=fname):
            continue
        en_text, jp_text, txt_src, hint_char = _resolve_real_en(ident)
        if not en_text:
            continue
        rec = db_records.get(uid // 100)
        char_name = (rec.unit_name if rec and rec.unit_name else "") or hint_char or f"Unit {uid}"
        jp_path = jp_index.get(ident)
        target_dims = read_png_dimensions(jp_path) if (jp_path and jp_path.is_file()) else (512, 64)
        work_items.append({
            "qc_key": key,
            "entry_kind": ENTRY_SYNTHETIC,
            "ident": ident,
            "filename": fname,
            "character": char_name,
            "en_text": en_text,
            "jp_text": jp_text,
            "text_source": txt_src,
            "ref_path": None,
            "ref_origin": "",
            "ref_dims": target_dims,
            "jp_path": jp_path,
        })

    # Curated / custom synthetic calibration probes (non-unit sample_* keys)
    probe_map: dict[str, _SampleSpec] = {}
    for sp in builtin_probes:
        probe_map[sp.qc_key] = sp
    for sp in custom_probes:
        probe_map[sp.qc_key] = sp
    for sp in probe_map.values():
        if _matches_qc_filter(tokens, qc_key=sp.qc_key, ident=None, filename=f"{sp.qc_key}.png"):
            work_items.append({
                "qc_key": sp.qc_key,
                "entry_kind": ENTRY_SYNTHETIC,
                "ident": None,
                "filename": f"{sp.qc_key}.png",
                "character": sp.character,
                "en_text": sp.en_text,
                "jp_text": sp.jp_text,
                "text_source": sp.source_label,
                "ref_path": None,
                "ref_origin": "",
                "ref_dims": (sp.width, sp.height),
                "jp_path": None,
            })

    if not work_items:
        raise ValueError(
            "No matching Serif QC entries found (checked official paired assets, overrides, samples, and dictionary probes)."
        )

    runs_root = qc_root / "runs"
    if guard is not None:
        guard.assert_run_writable(runs_root)
    if not runs_root.resolve().is_relative_to(qc_root):
        raise ProtectedPathError("Serif QC history must remain inside its work directory.")
    runs_root.mkdir(parents=True, exist_ok=True)
    run_root = Path(tempfile.mkdtemp(prefix=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-"), dir=runs_root))
    run_id = run_root.name
    jp_out_dir = run_root / "JP"
    ref_out_dir = run_root / "Original"
    gen_out_dir = run_root / "Generated"
    sheets_run_dir = run_root / "sheets"
    jp_out_dir.mkdir()
    ref_out_dir.mkdir()
    gen_out_dir.mkdir()
    sheets_run_dir.mkdir()

    choices = _read_serif_choices(selection_path)
    rows: list[dict[str, str]] = []
    rendered_count = 0
    missing_glyph_items = 0

    for item in work_items:
        qc_key = item["qc_key"]
        entry_kind = item["entry_kind"]
        ident = item["ident"]
        uid_str = str(ident[0]) if ident is not None else ""
        var_str = ident[1] if ident is not None else ""
        var_label = variant_display_label(var_str) if var_str else ""
        fname = item["filename"]
        jp_path: Optional[Path] = item["jp_path"]
        ref_path: Optional[Path] = item["ref_path"]

        jp_snap: Optional[Path] = None
        jp_dims: Optional[tuple[int, int]] = None
        if jp_path is not None and jp_path.is_file():
            jp_dims = read_png_dimensions(jp_path)
            jp_snap = jp_out_dir / jp_path.name
            shutil.copy2(jp_path, jp_snap)

        ref_snap: Optional[Path] = None
        ref_sha = ""
        ref_dims: tuple[int, int] = item["ref_dims"]
        if ref_path is not None and ref_path.is_file():
            ref_sha = sha256_file(ref_path)
            ref_snap = ref_out_dir / ref_path.name
            shutil.copy2(ref_path, ref_snap)
            if sha256_file(ref_snap) != ref_sha:
                raise RuntimeError(f"Serif QC reference changed during snapshot: {ref_path}")

        target_dims = jp_dims or ref_dims
        cand_path = gen_out_dir / fname
        en_text = item["en_text"]

        status = "UNMAPPED_TEXT"
        meta: dict[str, Any] = {}
        metrics: dict[str, str] = {}
        metrics_note = ""
        cand_sha = ""

        if en_text:
            try:
                meta = render_serif_png(en_text, target_dims[0], target_dims[1], font, cand_path)
                status = "RENDERED" if entry_kind == ENTRY_PAIRED else "SYNTHETIC_BENCHMARK"
                rendered_count += 1
                cand_sha = sha256_file(cand_path)
                if meta.get("missing_glyphs"):
                    missing_glyph_items += 1
            except SerifFitError:
                status = "EMPTY_DRAFT"

        if status in {"RENDERED", "SYNTHETIC_BENCHMARK"} and ref_snap is not None and ref_snap.is_file():
            if ref_dims == target_dims:
                metrics = measure_qc_pair(ref_snap, cand_path)
            else:
                metrics_note = f"REF_DIM_MISMATCH ({ref_dims[0]}x{ref_dims[1]} vs {target_dims[0]}x{target_dims[1]})"

        rows.append({
            "qc_key": qc_key,
            "entry_kind": entry_kind,
            "unit_id": uid_str,
            "variant": var_str,
            "variant_label": var_label,
            "filename": fname,
            "character": item["character"],
            "target_style": "PINK",
            "dimensions": f"{target_dims[0]}x{target_dims[1]}",
            "reference_dimensions": f"{ref_dims[0]}x{ref_dims[1]}" if ref_snap else "",
            "text_source": item["text_source"],
            "en_text": en_text,
            "jp_text": item["jp_text"],
            "jp_path": str(jp_path) if jp_path else "",
            "jp_snapshot": str(jp_snap) if jp_snap else "",
            "reference_path": str(ref_path) if ref_path else "",
            "reference_origin": item["ref_origin"],
            "reference_snapshot": str(ref_snap) if ref_snap else "",
            "active_en_path": str(active_paths[ident]) if (ident is not None and ident in active_paths) else "",
            "candidate_path": str(cand_path) if cand_sha else "",
            "status": status,
            "selection": choices.get(qc_key, "KEEP") if cand_sha else "KEEP",
            "run_id": run_id,
            "reference_sha256": ref_sha,
            "candidate_sha256": cand_sha,
            "font_path": str(font),
            "font_size": str(meta.get("font_size", "")) if meta else "",
            "scale_x": f"{float(meta['scale_x']):.4f}" if "scale_x" in meta else "",
            "height_ratio": f"{float(meta['height_ratio']):.4f}" if "height_ratio" in meta else "",
            "ink_fill_pct": _measure_ink_fill_pct(cand_path) if cand_sha else "",
            "ref_ink_fill_pct": _measure_ink_fill_pct(ref_snap) if ref_snap else "",
            "jp_ink_fill_pct": _measure_ink_fill_pct(jp_snap) if jp_snap else "",
            "fallback_fonts": ", ".join(meta.get("fallback_fonts") or []),
            "fallback_glyphs": "".join(meta.get("fallback_glyphs") or []),
            "missing_glyphs": "".join(meta.get("missing_glyphs") or []),
            "alpha_iou_pct": metrics.get("alpha_iou_pct", ""),
            "pixel_mae_pct": metrics.get("pixel_mae_pct", ""),
            "reference_bounds": metrics.get("reference_bounds", ""),
            "candidate_bounds": metrics.get("candidate_bounds", ""),
            "metrics_note": metrics_note,
        })

    # Write sorted unpaired_qc_template.csv for quick real-EN calibration onboarding.
    unpaired_template_rows.sort(key=lambda r: r["_sort"])
    template_fields = (
        "filename", "unit_id", "variant", "reference_origin",
        "en_dimensions", "jp_dimensions", "suspected_two_line", "en_text", "jp_text",
    )
    with template_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=template_fields)
        writer.writeheader()
        for r in unpaired_template_rows:
            writer.writerow({k: r[k] for k in template_fields})

    archived_manifest = run_root / "qc_manifest.csv"
    with archived_manifest.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=SERIF_QC_FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    run_sheets = (
        write_serif_qc_contact_sheets(rows, sheets_run_dir)
        if generate_contact_sheets
        else []
    )
    render_serif_qc_html(
        rows, run_root / "qc.html", embed_images=embed_images, choices=choices, sheet_paths=run_sheets
    )

    metadata = {
        "run_id": run_id,
        "quria_version": __version__,
        "module": "serif",
        "typography_sha256": sha256_file(Path(typography.__file__)),
        "layout_sha256": sha256_file(Path(serif_layout.__file__)),
        "font": str(font),
        "font_sha256": sha256_file(font),
        "master_db_sha256": sha256_file(master_db) if master_db and master_db.is_file() else "",
        "total": len(rows),
        "rendered": rendered_count,
        "paired_official": sum(1 for r in rows if r["entry_kind"] == ENTRY_PAIRED),
        "synthetic_probes": sum(1 for r in rows if r["entry_kind"] == ENTRY_SYNTHETIC),
        "missing_glyph_items": missing_glyph_items,
        "unpaired_official_count": len(unpaired_template_rows),
        "sheets": [p.name for p in run_sheets],
    }
    (run_root / "run.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    shutil.copy2(archived_manifest, manifest_path)
    if sheets_latest_dir.exists():
        shutil.rmtree(sheets_latest_dir)
    sheets_latest_dir.mkdir(parents=True, exist_ok=True)
    latest_sheets: list[Path] = []
    for sheet in run_sheets:
        dest = sheets_latest_dir / sheet.name
        shutil.copy2(sheet, dest)
        latest_sheets.append(dest)

    render_serif_qc_html(
        rows, gallery_path, embed_images=embed_images, choices=choices, sheet_paths=latest_sheets
    )

    if guard is not None and pre_snapshots is not None:
        violations = guard.verify_snapshots_unchanged(pre_snapshots, allow_global_additions=False)
        if violations:
            raise ProtectedPathError("Protected folder modified during Serif QC: " + "; ".join(violations))

    return {
        "module": "serif",
        "gallery": gallery_path,
        "manifest": manifest_path,
        "template": template_path,
        "sheets": latest_sheets,
        "sheets_dir": sheets_latest_dir,
        "rows": rows,
        "rendered": rendered_count,
        "total": len(rows),
        "missing_glyph_items": missing_glyph_items,
        "unpaired_official_count": len(unpaired_template_rows),
        "embed_images": embed_images,
        "run_id": run_id,
        "run_dir": run_root,
    }


def set_serif_qc_selection(
    config: QuriaConfig,
    qc_key: str,
    selection: str,
    *,
    embed_images: Optional[bool] = None,
) -> Path:
    """Record a non-destructive Serif QC selection without modifying active provenance files."""
    if selection not in CHOICES:
        raise ValueError(f"Unknown Serif QC selection: {selection}")
    qc_root = _serif_qc_root(config)
    manifest_path = qc_root / "qc_manifest.csv"
    if not manifest_path.is_file():
        raise FileNotFoundError("Generate Serif QC before recording review selections.")
    with manifest_path.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    row = next((r for r in rows if r.get("qc_key") == qc_key), None)
    if row is None or (selection == "PROPOSE_QURIA" and not (row.get("candidate_path") or "").strip()):
        raise ValueError("The selected Serif QC entry has no rendered candidate.")

    path = qc_root / "selections.csv"
    choices = _read_serif_choices(path)
    choices[qc_key] = selection
    temp = qc_root / "selections.tmp"
    row_filenames = {r.get("qc_key", ""): r.get("filename", "") for r in rows}
    with temp.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=("qc_key", "filename", "selection"))
        writer.writeheader()
        for key, choice in sorted(choices.items()):
            writer.writerow({
                "qc_key": key,
                "filename": row_filenames.get(key, ""),
                "selection": choice,
            })
    temp.replace(path)

    effective_embed = False if embed_images is None else bool(embed_images)
    sheets_dir = qc_root / "sheets"
    sheets = sorted(sheets_dir.glob("*.png")) if sheets_dir.is_dir() else []
    render_serif_qc_html(
        rows, qc_root / "qc.html", embed_images=effective_embed, choices=choices, sheet_paths=sheets
    )
    return path
