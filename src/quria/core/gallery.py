"""Portable Base64 HTML gallery & PNG contact-sheet builder."""

from __future__ import annotations

import base64
import csv
import html
import os
import shutil
from collections import Counter
from pathlib import Path
from typing import Any, Optional

from quria import APP_BRANDING, __version__
from quria.core.config import discover_jp_textures
from quria.core.name_paths import SERIF_RE
from quria.core.name_paths import require_name_textures
from quria.core.typography import draw_ui_text_with_fallback

try:
    from PIL import Image, ImageDraw, ImageFont

    PIL_AVAILABLE = True
except ImportError:
    Image = None  # type: ignore[assignment]
    ImageDraw = None  # type: ignore[assignment]
    ImageFont = None  # type: ignore[assignment]
    PIL_AVAILABLE = False


def is_truthy(value: str | bool | None) -> bool:
    if isinstance(value, bool):
        return value
    return (value or "").strip().lower() in {"true", "1", "yes"}


def encode_png_data_uri(path: Optional[Path]) -> str:
    """Encode a PNG file on disk as a portable Base64 data URI."""
    if path is None or not path.is_file():
        return ""
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _rel_url(target: Optional[Path], base_dir: Path) -> str:
    if target is None or not target.is_file():
        return ""
    try:
        rel = os.path.relpath(target.resolve(), base_dir.resolve())
        return Path(rel).as_posix()
    except ValueError:
        return target.resolve().as_uri()


def _load_ui_font(size: int) -> Any:
    candidates = [
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            try:
                return ImageFont.truetype(str(candidate), size=size)
            except OSError:
                pass
    return ImageFont.load_default()


def _make_checkerboard(size: tuple[int, int], tile: int = 8) -> Any:
    width, height = size
    board = Image.new("RGBA", size, (46, 53, 66, 255))
    draw = ImageDraw.Draw(board)
    alt = (60, 69, 86, 255)
    for y in range(0, height, tile):
        for x in range(0, width, tile):
            if ((x // tile) + (y // tile)) % 2 == 1:
                draw.rectangle(
                    (x, y, min(width - 1, x + tile - 1), min(height - 1, y + tile - 1)),
                    fill=alt,
                )
    return board


def make_thumbnail(path: Path, size: tuple[int, int]) -> Any:
    if not path.is_file():
        raise FileNotFoundError(f"Preview input does not exist: {path}")
    with Image.open(path) as source:
        image = source.convert("RGBA")
    image.thumbnail(size, Image.Resampling.LANCZOS)
    canvas = _make_checkerboard(size)
    x = (size[0] - image.width) // 2
    y = (size[1] - image.height) // 2
    canvas.alpha_composite(image, (x, y))
    return canvas.convert("RGB")



def scale_percent_value(value: Any, fallback: float) -> float:
    """Return a scale factor from either a numeric manifest value or a percent string."""
    try:
        text = str(value or "").strip().removesuffix("%")
        return float(text) / 100.0 if "%" in str(value) else float(text)
    except (TypeError, ValueError):
        return float(fallback)


def render_gallery_html(
    items: list[dict[str, Any]],
    gallery_path: Path,
    embed_images: bool = True,
    module_label: str = "Name",
    schema_label: str = "",
) -> Path:
    """Render an interactive dark-slate Quria review gallery.

    When `embed_images=True` (default), all JP and EN PNGs are embedded inline as
    `data:image/png;base64,...` data URIs so the HTML never breaks when moved or shared.
    """
    reports_dir = gallery_path.resolve().parent
    reports_dir.mkdir(parents=True, exist_ok=True)

    is_serif = (module_label or "").strip().lower() == "serif"

    def caption_actions(local_value: Any, repo_url: Any) -> str:
        local_path = Path(str(local_value)) if local_value else None
        local_text = ""
        if local_path is not None and local_path.is_file():
            local_text = str(local_path.resolve())
        local_button = (
            f'<button type="button" class="caption-copy" data-copy="{html.escape(local_text, quote=True)}" title="Copy local filesystem path">Local</button>'
            if local_text else
            '<button type="button" class="caption-copy" disabled title="Local path unavailable">Local</button>'
        )
        raw_url = str(repo_url or "").strip()
        repo_button = (
            f'<button type="button" class="caption-copy" data-copy="{html.escape(raw_url, quote=True)}" title="Copy GitHub raw URL">Repo</button>'
            if raw_url else
            '<button type="button" class="caption-copy" disabled title="Local only — no repository URL">Repo</button>'
        )
        return f'<span class="caption-actions">{local_button}{repo_button}</span>'

    counts = Counter(str(item.get("bucket", "")) for item in items)
    padded_total = sum(1 for item in items if is_truthy(item.get("padded")))
    draft_total = sum(1 for item in items if is_truthy(item.get("draft_rendered")))
    existing_total = sum(
        1
        for item in items
        if str(item.get("bucket", "")) == "EXISTING" or bool(str(item.get("active_en_path") or "").strip())
    )
    unmapped_total = sum(
        1
        for item in items
        if str(item.get("mapping_status", "")) in {"UNMAPPED_JP_NAME", "UNMAPPED_TEXT"}
        or str(item.get("bucket", "")) == "UNMAPPED_TEXT"
    )

    extra_filters = ""
    if is_serif:
        for key, label, count in (
            ("DIMENSION_MISMATCH", "Dim Mismatch", sum(i.get("mapping_status") == "DIMENSION_MISMATCH" for i in items)),
            ("TWO_LINE", "Suspected two-line", sum(is_truthy(i.get("suspected_two_line")) for i in items)),
            ("SQUEEZE", "Squeezed", sum(float(i.get("scale_x") or 1) < 1 for i in items)),
            ("OVER_LIMIT_PROPOSAL", "Over-limit proposals", sum(is_truthy(i.get("limit_exceeded")) for i in items)),
        ):
            extra_filters += f'<button data-filter="{key}">{label} ({count})</button>'
    cards_html: list[str] = []
    for item in items:
        bucket = str(item.get("bucket", ""))
        texture_id = str(item.get("texture_id", ""))
        unit_id_str = str(item.get("unit_id", "") or texture_id)
        variant = str(item.get("variant", ""))
        variant_label = str(item.get("variant_label", ""))
        unit_name = str(item.get("unit_name", ""))
        unit_name_jp = str(item.get("unit_name_jp", ""))
        folder_name = str(item.get("folder_name", ""))
        target_style = str(item.get("target_style", ""))
        jp_dims = str(item.get("jp_dimensions", ""))
        voice_en = str(item.get("voice_en", ""))
        mapping_status = str(item.get("mapping_status", ""))
        source_text_jp = str(item.get("source_text_jp", ""))
        target_text_en = str(item.get("target_text_en", ""))
        padded = is_truthy(item.get("padded"))
        pad_offset = str(item.get("padding_offset", ""))
        draft_rendered = is_truthy(item.get("draft_rendered"))
        has_existing = bucket == "EXISTING" or bool(str(item.get("active_en_path") or "").strip())
        reason = str(item.get("reason", ""))
        resize_scale = float(item.get("resize_scale") or 1.0)
        height_ratio = float(item.get("height_ratio") or 1.0)
        limit_exceeded = is_truthy(item.get("limit_exceeded")) or str(item.get("problem", "")) == "OVER_LIMIT_PROPOSAL"
        squash_percent = f"{float(item.get('scale_x') or 1.0) * 100:.1f}%"
        resize_percent = f"{resize_scale * 100:.1f}%"
        height_percent = f"{height_ratio * 100:.1f}%"

        jp_path_raw = item.get("jp_path")
        jp_path = Path(jp_path_raw) if jp_path_raw else None
        out_path_raw = item.get("output_path")
        out_path = Path(out_path_raw) if out_path_raw else None
        src_en_raw = item.get("source_en_path")
        src_en_path = Path(src_en_raw) if src_en_raw else None

        preview_target = out_path if (out_path and out_path.is_file()) else src_en_path
        if draft_rendered and out_path and out_path.is_file():
            en_label = "Draft Rendered"
        elif out_path and out_path.is_file():
            en_label = "Staged Output"
        else:
            en_label = str(item.get("en_source_label") or "EN Reference")

        if embed_images:
            jp_src = encode_png_data_uri(jp_path)
            en_src = encode_png_data_uri(preview_target)
        else:
            jp_src = _rel_url(jp_path, reports_dir)
            en_src = _rel_url(preview_target, reports_dir)

        jp_img_html = (
            f'<img src="{html.escape(jp_src)}" alt="JP source" loading="lazy">'
            if jp_src
            else '<div class="empty">JP asset unavailable</div>'
        )
        en_img_html = (
            f'<img src="{html.escape(en_src)}" alt="EN preview" loading="lazy">'
            if en_src
            else '<div class="empty">No EN asset yet</div>'
        )

        is_unmapped = mapping_status in {"UNMAPPED_JP_NAME", "UNMAPPED_TEXT"} or bucket == "UNMAPPED_TEXT"
        title_text = unit_name or (f"(Unmapped JP: {unit_name_jp})" if unit_name_jp else "(Unmapped)")
        search_text = (
            f"{texture_id} {unit_id_str} {variant} {variant_label} {unit_name} {unit_name_jp} "
            f"{folder_name} {bucket} {voice_en} {mapping_status} {source_text_jp} {target_text_en} "
            f"{'padded' if padded else ''} {'over limit' if limit_exceeded else ''}"
        ).lower()

        pad_badge = f' | Padded: <code>{html.escape(pad_offset)}</code>' if padded else ""
        va_badge = f' | VA: <code>{html.escape(voice_en)}</code>' if voice_en else ""
        unmapped_label = "UNMAPPED TEXT" if is_serif else "UNMAPPED JP"
        unmapped_pill = f'<span class="badge UNMAPPED">{unmapped_label}</span>' if (is_unmapped and bucket != "UNMAPPED_TEXT") else ""
        variant_pill = ""
        if is_serif and variant:
            v_tag = f"_{variant}" if variant != "base" else "base"
            v_desc = f" ({variant_label})" if variant_label else ""
            variant_pill = f'<span class="badge VARIANT">{html.escape(v_tag)}{html.escape(v_desc)}</span>'

        serif_lines_html = ""
        serif_details_html = ""
        compare_images_html = ""
        reason_line = reason
        two = is_truthy(item.get("suspected_two_line"))
        mismatch = mapping_status == "DIMENSION_MISMATCH"
        scale = float(item.get("scale_x") or 1)
        size_html = f"Size: <code>{html.escape(jp_dims)}</code>"
        comparison = ""
        checker_cls = "checker serif-checker" if is_serif else "checker"
        if is_serif:
            raw_box = str(item.get("ink_bbox") or "")
            visible = str(item.get("visible_ink_bbox") or "")

            def ink_size(value):
                import ast
                try:
                    l, t, r, b = ast.literal_eval(value)
                    return f"{r-l}×{b-t}"
                except (ValueError, TypeError, SyntaxError):
                    return "—"

            action = str(item.get("dimension_action") or "")
            if action:
                variant_pill += f' <span class="badge VARIANT">{html.escape(action)}</span>'
            if two:
                variant_pill += ' <span class="badge UNMAPPED">Suspected two-line</span>'
            if scale < 0.70:
                variant_pill += f' <span class="badge UNMAPPED">Squash {squash_percent} · Review</span>'
            elif scale < 1.0:
                variant_pill += f' <span class="badge VARIANT">Squash {squash_percent}</span>'
            if height_ratio < 1.0:
                variant_pill += f' <span class="badge UNMAPPED">Height {height_percent} · Review</span>'
            if limit_exceeded:
                variant_pill += ' <span class="badge OVER_LIMIT_PROPOSAL">OVER_LIMIT_PROPOSAL</span>'

            def _image_src(path: Optional[Path]) -> str:
                if path is None or not path.is_file():
                    return ""
                return encode_png_data_uri(path) if embed_images else _rel_url(path, reports_dir)

            def _serif_figure(actions_html: str, caption_text: str, path: Optional[Path], alt: str) -> str:
                src = _image_src(path)
                if not src:
                    return ""
                return (
                    f'<figure><figcaption>{actions_html}<span>{caption_text}</span></figcaption>'
                    f'<div class="checker serif-checker"><img loading="lazy" src="{html.escape(src)}" alt="{html.escape(alt)}"></div></figure>'
                )

            output_exists = bool(out_path and out_path.is_file())
            out_resolved = out_path.resolve() if output_exists and out_path is not None else None
            ref_raw = item.get("reference_path")
            ref_path = Path(ref_raw) if ref_raw else None
            ref_exists = bool(ref_path and ref_path.is_file())
            active_raw = item.get("active_en_path")
            active_path = Path(active_raw) if active_raw else None
            active_exists = bool(active_path and active_path.is_file())
            src_exists = bool(src_en_path and src_en_path.is_file())

            seen_resolved: set[Path] = set()
            if jp_path and jp_path.is_file():
                seen_resolved.add(jp_path.resolve())
            if out_resolved is not None:
                seen_resolved.add(out_resolved)

            global_datamine_html = ""
            if (
                ref_exists
                and ref_path is not None
                and ref_path.resolve() not in seen_resolved
                and (not active_exists or active_path is None or ref_path.resolve() != active_path.resolve())
            ):
                ref_resolved = ref_path.resolve()
                same_as_src = bool(src_exists and src_en_path is not None and src_en_path.resolve() == ref_resolved)
                ref_label = html.escape(str(item.get("reference_label") or item.get("en_source_label") or "Original"))
                ref_dims = html.escape(str(item.get("reference_dimensions") or (item.get("en_dimensions") if same_as_src else "") or "—"))
                ref_local = item.get("reference_local_path") or (item.get("source_en_local_path") if same_as_src else "") or ref_path
                ref_repo = item.get("reference_repo_url") or (item.get("source_en_repo_url") if same_as_src else "")
                global_datamine_html = _serif_figure(
                    caption_actions(ref_local, ref_repo),
                    f"Global Datamine — {ref_label} ({ref_dims})",
                    ref_path,
                    "Global Datamine",
                )
                if global_datamine_html:
                    seen_resolved.add(ref_resolved)

            extra_source_html = ""
            if (
                src_exists
                and src_en_path is not None
                and src_en_path.resolve() not in seen_resolved
                and (not active_exists or active_path is None or src_en_path.resolve() != active_path.resolve())
            ):
                src_resolved = src_en_path.resolve()
                src_label = html.escape(str(item.get("en_source_label") or "EN Reference"))
                src_dims = html.escape(str(item.get("en_dimensions") or "—"))
                extra_source_html = _serif_figure(
                    caption_actions(item.get("source_en_local_path") or src_en_path, item.get("source_en_repo_url")),
                    f"EN Reference — {src_label} ({src_dims})",
                    src_en_path,
                    "EN reference",
                )
                if extra_source_html:
                    seen_resolved.add(src_resolved)

            existing_html = ""
            if active_exists and active_path is not None and active_path.resolve() not in seen_resolved:
                act_resolved = active_path.resolve()
                same_as_src = bool(src_exists and src_en_path is not None and src_en_path.resolve() == act_resolved)
                same_as_ref = bool(ref_exists and ref_path is not None and ref_path.resolve() == act_resolved)
                act_label = html.escape(str(
                    item.get("active_en_label")
                    or (item.get("en_source_label") if same_as_src else "")
                    or (item.get("reference_label") if same_as_ref else "")
                    or "Installed"
                ))
                act_dims = html.escape(str(
                    item.get("active_en_dimensions")
                    or (item.get("en_dimensions") if same_as_src else "")
                    or (item.get("reference_dimensions") if same_as_ref else "")
                    or "—"
                ))
                act_local = (
                    item.get("active_en_local_path")
                    or (item.get("source_en_local_path") if same_as_src else "")
                    or (item.get("reference_local_path") if same_as_ref else "")
                    or active_path
                )
                act_repo = (
                    item.get("active_en_repo_url")
                    or (item.get("source_en_repo_url") if same_as_src else "")
                    or (item.get("reference_repo_url") if same_as_ref else "")
                )
                existing_html = _serif_figure(
                    caption_actions(act_local, act_repo),
                    f"Existing — {act_label} ({act_dims})",
                    active_path,
                    "Existing EN",
                )
                if existing_html:
                    seen_resolved.add(act_resolved)

            staged_html = ""
            if output_exists and out_path is not None:
                metrics_suffix = f" · Squash {squash_percent} · Resize {resize_percent}"
                output_actions = caption_actions(
                    item.get("output_local_path") or out_path,
                    item.get("output_repo_url"),
                )
                if draft_rendered:
                    staged_caption = f"Product — Draft Rendered ({html.escape(jp_dims)}){metrics_suffix}"
                else:
                    action_label = {
                        "TWO_LINE_UNWRAPPED": "Unwrapped 1-Line",
                        "WIDTH_SQUEEZE": "Squeezed",
                        "SQUEEZE": "Squeezed",
                        "EDGE_CLEANED": "Edge Cleaned",
                        "ENLARGED": "Enlarged",
                        "RESIZED": "Resized",
                        "OVER_LIMIT_PROPOSAL": "Over-limit Proposal",
                        "PAD": "Lossless Pad",
                        "REFRAME": "Lossless Reframe",
                        "EXACT": "Exact",
                    }.get(action, "Staged")
                    staged_caption = f"Product — Staged Output — {action_label} ({html.escape(jp_dims)}){metrics_suffix}"
                staged_html = _serif_figure(output_actions, staged_caption, out_path, "Product output")

            jp_actions = caption_actions(
                item.get("jp_local_path") or jp_path,
                item.get("jp_repo_url"),
            )
            jp_caption = f"JP Datamine ({html.escape(jp_dims)})"
            compare_images_html = (
                f'<figure><figcaption>{jp_actions}<span>{jp_caption}</span></figcaption>'
                f'<div class="{checker_cls}">{jp_img_html}</div></figure>'
                + global_datamine_html + extra_source_html + existing_html + staged_html
            )

            diagnosis = "" if bucket == "EXISTING" else str(item.get("problem") or mapping_status or "")
            proposal = str(item.get("proposal") or "")
            if output_exists and action in {"TWO_LINE_UNWRAPPED", "WIDTH_SQUEEZE", "SQUEEZE", "EDGE_CLEANED"}:
                reason_line = {
                    "TWO_LINE_UNWRAPPED": "Separated two-line artwork staged as a single line for review.",
                    "WIDTH_SQUEEZE": "Width-only squeeze staged for review.",
                    "SQUEEZE": "Width-only squeeze staged for review.",
                    "EDGE_CLEANED": "Edge cleanup staged for review.",
                }.get(action, "Transformed EN artwork staged for review.")
            elif diagnosis or proposal:
                reason_line = " — ".join(part for part in (
                    diagnosis.replace("_", " ").title() if diagnosis else "",
                    proposal,
                ) if part)
            else:
                reason_line = reason

            technical_rows = (
                ("EN Source / Reference", str(item.get("en_source_label") or "No EN asset")),
                ("Folder", folder_name or "—"),
                ("VA", voice_en or "—"),
                ("Active in Patch", str(item.get("active_en_path") or "Not installed in an organized patch folder")),
                ("Source Path", str(src_en_path or "—")),
                ("Reference Path", str(item.get("reference_path") or "—")),
                ("Raw ink bounds", raw_box or "—"),
                ("Visible ink bounds", visible or "—"),
                ("Ink dimensions raw / visible", f"{ink_size(raw_box)} / {ink_size(visible)}"),
                ("Squash", squash_percent),
                ("Resize", resize_percent),
                ("Height ratio", height_percent),
                ("Limit exceeded", "True — OVER_LIMIT_PROPOSAL" if limit_exceeded else "False"),
                ("Problem / Diagnosis", diagnosis or "—"),
                ("Proposal / Next Step", proposal or reason or "—"),
            )
            details_rows = "".join(
                f'<div><strong>{html.escape(label)}:</strong> <code>{html.escape(value)}</code></div>'
                for label, value in technical_rows
            )
            serif_details_html = (
                '<details class="serif-technical"><summary>ⓘ Technical details</summary>'
                f'<div class="technical-grid">{details_rows}</div></details>'
            )

            if bucket not in {"EXISTING", "EXACT_MATCH"}:
                attrs = (
                    f'data-filename="{html.escape(str(item.get("filename", "")), quote=True)}" '
                    f'data-unit="{html.escape(unit_id_str, quote=True)}" '
                    f'data-variant="{html.escape(variant, quote=True)}"'
                )
                composer = (
                    f'<div class="serif-composer" {attrs}>'
                    f'<label>EN Serif <input class="serif-en" aria-label="EN Serif" value="{html.escape(target_text_en, quote=True)}"></label>'
                    f'<label>JP (optional) <input class="serif-jp" aria-label="JP transcription" value="{html.escape(source_text_jp, quote=True)}"></label>'
                    '</div>'
                )
                transformed_output = output_exists and action in {
                    "TWO_LINE_UNWRAPPED", "WIDTH_SQUEEZE", "SQUEEZE", "EDGE_CLEANED"
                }
                if transformed_output:
                    serif_lines_html = (
                        '<details class="serif-override"><summary>Override EN text…</summary>'
                        f'{composer}</details>'
                    )
                else:
                    serif_lines_html = composer
        else:
            compare_images_html = (
                f'<figure><figcaption>JP Datamine</figcaption><div class="{checker_cls}">{jp_img_html}</div></figure>'
                f'<figure><figcaption>{html.escape(en_label)}</figcaption><div class="{checker_cls}">{en_img_html}</div></figure>'
                f'{comparison}'
            )

        id_display = unit_id_str if is_serif else texture_id
        compare_cls = "compare serif-compare" if is_serif else "compare"
        checker_cls = "checker serif-checker" if is_serif else "checker"
        meta_html = (
            ""
            if is_serif
            else f'<div class="meta">Folder: <code>{html.escape(folder_name)}</code> | '
                 f'Style: <code class="style-{html.escape(target_style)}">{html.escape(target_style)}</code> | '
                 f'{size_html}{pad_badge}{va_badge}</div>'
        )

        cards_html.append(
            f"""
            <article class="card" data-two="{int(two)}" data-mismatch="{int(mismatch)}" data-squeezed="{int(scale < 1)}" data-limit="{'1' if limit_exceeded else '0'}" data-bucket="{html.escape(bucket)}" data-existing="{'1' if has_existing else '0'}" data-padded="{'1' if padded else '0'}" data-draft="{'1' if draft_rendered else '0'}" data-unmapped="{'1' if is_unmapped else '0'}" data-search="{html.escape(search_text)}">
              <header>
                <span class="badge {html.escape(bucket)}">{html.escape("NONE" if not is_serif and bucket == "SPECIAL_STYLE_REVIEW" else bucket)}</span>
                {variant_pill}
                {unmapped_pill}
                <strong>{html.escape(id_display)}</strong> &mdash; {html.escape(title_text)}
              </header>
              {meta_html}
              {serif_lines_html}
              <div class="{compare_cls}">
                {compare_images_html}
              </div>
              {serif_details_html}
              <p class="reason">{html.escape(reason_line)}</p>
            </article>
            """
        )

    mode_badge = "Self-Contained Base64 HTML" if embed_images else "Lightweight Relative-Path HTML"
    schema_pill = f" | DB Schema: <code>{html.escape(schema_label)}</code>" if schema_label else ""

    gallery_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="generator" content="{html.escape(APP_BRANDING)} v{html.escape(__version__)}">
<title>{html.escape(APP_BRANDING)} — {html.escape(module_label)} Gallery</title>
<style>
  :root {{
    --bg: #11151e;
    --surface: #19202d;
    --border: #2a3447;
    --text: #e9eef7;
    --muted: #98a6bd;
    --gold: #f4c86a;
    --pink: #f576ae;
  }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: system-ui, -apple-system, "Segoe UI", sans-serif; margin: 0; padding: 22px; background: var(--bg); color: var(--text); }}
  .hero {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 10px; border-bottom: 1px solid var(--border); padding-bottom: 12px; margin-bottom: 16px; }}
  .hero h1 {{ margin: 0; font-size: 1.35rem; background: linear-gradient(90deg, var(--gold), var(--pink)); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }}
  .hero .sub {{ font-size: 0.85rem; color: var(--muted); }}
  .toolbar {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px; align-items: center; }}
  .toolbar button {{ background: var(--surface); color: var(--text); border: 1px solid var(--border); border-radius: 7px; padding: 6px 12px; cursor: pointer; font-size: 0.84rem; transition: border-color 0.15s; }}
  .toolbar button:hover {{ border-color: var(--gold); }}
  .toolbar button.active {{ background: linear-gradient(90deg, #3b2f16, #3d1d30); border-color: var(--gold); color: #fff; font-weight: 600; }}
  .toolbar #serif-export {{ background: linear-gradient(90deg, #3b2f16, #3d1d30); border-color: var(--gold); color: #fff; font-weight: 600; }}
  .toolbar input {{ background: var(--surface); color: var(--text); border: 1px solid var(--border); border-radius: 7px; padding: 7px 11px; min-width: 260px; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax({'560px' if is_serif else '460px'}, 1fr)); gap: 14px; }}
  .card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 13px; }}
  .card.hidden {{ display: none; }}
  .meta {{ font-size: 0.83rem; color: var(--muted); margin: 6px 0 10px; }}
  .meta code {{ color: #dbe7fb; }}
  .muted {{ color: var(--muted); }}
  .serif-composer {{ display: flex; flex-wrap: wrap; align-items: flex-end; gap: 8px; margin: 0 0 10px; padding: 9px 10px; background: #131924; border: 1px solid var(--border); border-radius: 7px; }}
  .serif-composer label {{ display: flex; flex: 1 1 220px; flex-direction: column; gap: 4px; color: var(--muted); font-size: 0.8rem; }}
  .serif-composer input {{ width: 100%; min-width: 0; background: var(--surface); color: var(--text); border: 1px solid var(--border); border-radius: 7px; padding: 7px 11px; }}
  .serif-override {{ margin: 0 0 10px; }}
  .serif-override summary, .serif-technical summary {{ cursor: pointer; color: var(--gold); font-size: 0.8rem; padding: 6px 0; }}
  .serif-technical {{ margin-top: 8px; padding-top: 6px; border-top: 1px solid var(--border); }}
  .serif-technical .technical-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 6px 12px; font-size: 0.75rem; color: var(--muted); }}
  .serif-technical code {{ color: #dbe7fb; white-space: normal; overflow-wrap: anywhere; }}
  .style-GOLDEN {{ color: var(--gold) !important; font-weight: 600; }}
  .style-PINK {{ color: var(--pink) !important; font-weight: 600; }}
  .compare {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }}
  .compare.serif-compare {{ grid-template-columns: 1fr; gap: 8px; }}
  figure {{ margin: 0; }}
  figcaption {{ display: flex; flex-wrap: wrap; align-items: center; gap: 4px; font-size: 0.77rem; line-height: 1; color: var(--muted); margin-bottom: 4px; }}
  .caption-actions {{ display: inline-flex; align-items: center; gap: 3px; flex: 0 0 auto; }}
  .caption-copy {{ height: 12px; padding: 0 3px; border: 1px solid var(--border); border-radius: 3px; background: #202a3a; color: #dbe7fb; font: inherit; font-size: 0.58rem; line-height: 1; cursor: pointer; }}
  .caption-copy:hover {{ border-color: var(--gold); }}
  .caption-copy:disabled {{ opacity: 0.32; cursor: not-allowed; }}
  .OVER_LIMIT_PROPOSAL {{ background: #991b1b; color: #fff; border: 1px solid #ef4444; }}
  .checker {{ min-height: 78px; display: flex; align-items: center; justify-content: center; border-radius: 7px; padding: 6px;
    background-image: linear-gradient(45deg, #272f3d 25%, transparent 25%), linear-gradient(-45deg, #272f3d 25%, transparent 25%),
      linear-gradient(45deg, transparent 75%, #272f3d 75%), linear-gradient(-45deg, transparent 75%, #272f3d 75%);
    background-size: 16px 16px; background-position: 0 0, 0 8px, 8px -8px, -8px 0; background-color: #1c222e; }}
  .checker.serif-checker {{ min-height: 54px; padding: 8px 10px; }}
  .checker img {{ max-width: 100%; height: auto; }}
  .empty {{ color: #64748b; font-size: 0.83rem; }}
  .reason {{ font-size: 0.81rem; color: #cbd5e1; margin: 9px 0 0; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 1; -webkit-box-orient: vertical; }}
  .badge {{ display: inline-block; padding: 2px 7px; border-radius: 5px; font-size: 0.71rem; font-weight: 700; margin-right: 5px; }}
  .EXISTING {{ background: #1e3a5f; color: #93c5fd; }}
  .EXACT_MATCH {{ background: #14532d; color: #86efac; }}
  .NEEDS_RECOLOR {{ background: #5c3a0d; color: var(--gold); }}
  .MISSING_MASTER {{ background: #4c1d59; color: #f5b8db; }}
  .UNMAPPED_TEXT {{ background: #7c2d12; color: #fdba74; }}
  .SPECIAL_STYLE_REVIEW {{ background: #7f1d1d; color: #fca5a5; }}
  .UNMAPPED {{ background: #7c2d12; color: #fdba74; }}
  .VARIANT {{ background: #263147; color: #f4c86a; }}
  footer {{ margin-top: 22px; padding-top: 12px; border-top: 1px solid var(--border); font-size: 0.8rem; color: var(--muted); text-align: center; }}
</style>
</head>
<body>
  <div class="hero">
    <h1>{html.escape(APP_BRANDING)}</h1>
    <div class="sub">Version: <code>v{html.escape(__version__)}</code> | Module: <code>{html.escape(module_label)}</code> | Items: <strong>{len(items)}</strong> | Mode: <code>{html.escape(mode_badge)}</code>{schema_pill}</div>
  </div>
  <div class="toolbar">
    <button class="active" data-filter="ALL">All ({len(items)})</button>
    <button data-filter="EXACT_MATCH">Exact Match ({counts["EXACT_MATCH"]})</button>
    {'' if is_serif else f'<button data-filter="NEEDS_RECOLOR">Needs Recolor ({counts["NEEDS_RECOLOR"]})</button>'}
    <button data-filter="PADDED">Padded ({padded_total})</button>
    {extra_filters}
    <button data-filter="DRAFT_RENDERED">Draft Rendered ({draft_total})</button>
    <button data-filter="MISSING_MASTER">Missing Master ({counts['MISSING_MASTER']})</button>
    <button data-filter="UNMAPPED_JP">{'Unmapped Text' if is_serif else 'Unmapped JP'} ({unmapped_total})</button>
    <button data-filter="SPECIAL_STYLE_REVIEW">{"Special Review" if is_serif else "None / skipped"} ({counts['SPECIAL_STYLE_REVIEW']})</button>
    <button data-filter="EXISTING">Existing ({existing_total})</button>
    <input id="search" type="search" placeholder="{'Filter by unit ID, variant, character, or JP/EN serif text...' if is_serif else 'Filter by ID, EN/JP name, VA, or folder...'}">
    <button id="serif-export" type="button" {'hidden' if not is_serif else ''}>Download Serif Translations CSV</button>
  </div>
  <main class="grid" id="grid">
    {''.join(cards_html)}
  </main>
  <footer>Generated by {html.escape(APP_BRANDING)} (v{html.escape(__version__)}) &bull; {html.escape(mode_badge)}</footer>
<script>
function serifTranslationsCSV() {{
  const rows = [['filename', 'unit_id', 'variant', 'en_text', 'jp_text']];
  document.querySelectorAll('.serif-composer').forEach(card => {{
    const en = card.querySelector('.serif-en').value.trim();
    if (en) rows.push([card.dataset.filename, card.dataset.unit, card.dataset.variant, en, card.querySelector('.serif-jp').value.trim()]);
  }});
  return '\ufeff' + rows.map(row => row.map(value => '"' + String(value).replaceAll('"', '""') + '"').join(',')).join('\\r\\n') + '\\r\\n';
}}
async function quriaCopyCaptionText(value) {{
  if (typeof navigator !== 'undefined' && navigator.clipboard && navigator.clipboard.writeText) {{
    try {{ await navigator.clipboard.writeText(value); return; }} catch (error) {{}}
  }}
  const area = document.createElement('textarea');
  area.value = value;
  area.setAttribute('readonly', '');
  area.style.position = 'fixed';
  area.style.opacity = '0';
  document.body.appendChild(area);
  area.select();
  const copied = document.execCommand('copy');
  area.remove();
  if (!copied) throw new Error('Clipboard copy failed');
}}
document.addEventListener('click', async event => {{
  const button = event.target.closest('button.caption-copy[data-copy]');
  if (!button || button.disabled) return;
  const original = button.textContent;
  try {{
    await quriaCopyCaptionText(button.dataset.copy);
    button.textContent = 'Copied';
  }} catch (error) {{
    button.textContent = 'Copy failed';
  }}
  setTimeout(() => {{ button.textContent = original; }}, 1000);
}});

document.getElementById('serif-export').addEventListener('click', () => {{
  const url = URL.createObjectURL(new Blob([serifTranslationsCSV()], {{type: 'text/csv;charset=utf-8'}}));
  const a = document.createElement('a'); a.href = url; a.download = 'serif_translations.csv'; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}});

  let activeFilter = 'ALL';
  const buttons = document.querySelectorAll('.toolbar button[data-filter]');
  const searchInput = document.getElementById('search');
  const cards = document.querySelectorAll('.card');
  function applyFilters() {{
    const q = searchInput.value.trim().toLowerCase();
    cards.forEach(card => {{
      let matchBucket = activeFilter === 'ALL' || card.dataset.bucket === activeFilter;
      if (activeFilter === 'EXISTING') matchBucket = card.dataset.existing === '1' || card.dataset.bucket === 'EXISTING';
      if (activeFilter === 'TWO_LINE') matchBucket = card.dataset.two === '1';
      if (activeFilter === 'DIMENSION_MISMATCH') matchBucket = card.dataset.mismatch === '1';
      if (activeFilter === 'SQUEEZE') matchBucket = card.dataset.squeezed === '1';
      if (activeFilter === 'OVER_LIMIT_PROPOSAL') matchBucket = card.dataset.limit === '1';
      if (activeFilter === 'PADDED') matchBucket = card.dataset.padded === '1';
      if (activeFilter === 'DRAFT_RENDERED') matchBucket = card.dataset.draft === '1';
      if (activeFilter === 'UNMAPPED_JP') matchBucket = card.dataset.unmapped === '1';
      const matchSearch = !q || card.dataset.search.includes(q);
      card.classList.toggle('hidden', !(matchBucket && matchSearch));
    }});
  }}
  buttons.forEach(btn => btn.addEventListener('click', () => {{
    buttons.forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    activeFilter = btn.dataset.filter;
    applyFilters();
  }}));
  searchInput.addEventListener('input', applyFilters);
</script>
</body>
</html>
"""
    gallery_path.write_text(gallery_html, encoding="utf-8")
    return gallery_path


def write_contact_sheets(
    entries: list[dict[str, Any]],
    output_prefix: str,
    previews_dir: Path,
    images_per_entry: int,
    rows_per_sheet: int,
    *,
    stacked_wide: bool = False,
) -> list[Path]:
    """Render checkerboard PNG contact sheets grouped by review bucket."""
    if not PIL_AVAILABLE:
        raise RuntimeError("Pillow is required to build contact sheets. Install with: pip install Pillow")

    previews_dir.mkdir(parents=True, exist_ok=True)
    columns = 2 if stacked_wide else 3
    card_width = 780 if stacked_wide else 540
    card_height = (104 + images_per_entry * 72) if stacked_wide else 228
    outer = 18
    gap = 14
    images: list[Path] = []

    if not entries:
        entries = [{"title": "No items in this review bucket.", "images": []}]

    for page_number, offset in enumerate(range(0, len(entries), rows_per_sheet * columns), start=1):
        page_entries = entries[offset : offset + rows_per_sheet * columns]
        row_count = (len(page_entries) + columns - 1) // columns
        sheet_width = outer * 2 + columns * card_width + (columns - 1) * gap
        sheet_height = outer * 2 + row_count * card_height + (row_count - 1) * gap
        sheet = Image.new("RGB", (sheet_width, sheet_height), (21, 26, 36))
        draw = ImageDraw.Draw(sheet)
        title_font = _load_ui_font(16)
        label_font = _load_ui_font(12)
        detail_font = _load_ui_font(11)

        for index, entry in enumerate(page_entries):
            col = index % columns
            row = index // columns
            x = outer + col * (card_width + gap)
            y = outer + row * (card_height + gap)
            draw.rounded_rectangle(
                (x, y, x + card_width, y + card_height),
                radius=10,
                fill=(32, 39, 52),
                outline=(74, 86, 108),
                width=1,
            )
            draw_ui_text_with_fallback(
                sheet, draw, (x + 12, y + 9), str(entry["title"])[:96], title_font, (244, 200, 106), max_width=card_width - 24
            )
            detail = str(entry.get("detail", ""))
            if detail:
                draw_ui_text_with_fallback(
                    sheet, draw, (x + 12, y + 31), detail[:128], detail_font, (185, 197, 213), max_width=card_width - 24
                )

            image_entries = list(entry.get("images", []))
            if not image_entries:
                draw.text((x + 12, y + 94), "No visual items to display.", font=label_font, fill=(185, 197, 213))
                continue

            if stacked_wide:
                slot_w = card_width - 24
                slot_h = 48
                cur_y = y + 56
                for image_index in range(min(images_per_entry, len(image_entries))):
                    label, image_path = image_entries[image_index]
                    draw.text((x + 12, cur_y), str(label)[:64], font=label_font, fill=(219, 228, 240))
                    thumb = make_thumbnail(Path(image_path), (slot_w, slot_h))
                    sheet.paste(thumb, (x + 12, cur_y + 16))
                    draw.rectangle(
                        (x + 12, cur_y + 16, x + 12 + slot_w - 1, cur_y + 16 + slot_h - 1),
                        outline=(112, 126, 148),
                        width=1,
                    )
                    cur_y += slot_h + 24
            else:
                image_top = y + 60
                image_bottom = y + card_height - 12
                image_height = image_bottom - image_top - 20
                slot_width = (card_width - 24 - (images_per_entry - 1) * 8) // images_per_entry
                for image_index in range(images_per_entry):
                    slot_x = x + 12 + image_index * (slot_width + 8)
                    if image_index >= len(image_entries):
                        continue
                    label, image_path = image_entries[image_index]
                    draw.text((slot_x, image_top), str(label)[:32], font=label_font, fill=(219, 228, 240))
                    thumb = make_thumbnail(Path(image_path), (slot_width, image_height))
                    sheet.paste(thumb, (slot_x, image_top + 18))
                    draw.rectangle(
                        (slot_x, image_top + 18, slot_x + slot_width - 1, image_top + 18 + image_height - 1),
                        outline=(112, 126, 148),
                        width=1,
                    )

        suffix = "" if output_prefix == "exact_match_sample_sheet" else f"_{page_number:03d}"
        output_path = previews_dir / f"{output_prefix}{suffix}.png"
        sheet.save(output_path, format="PNG", optimize=True)
        images.append(output_path)

    return images


def build_previews_from_manifest(
    work_dir: Path,
    jp_dir: Path,
    embed_images: bool = True,
    output_html: Optional[Path] = None,
    module_label: str = "Name",
) -> dict[str, Any]:
    """Rebuild gallery.html (Base64 self-contained or relative) and PNG contact sheets from manifest.csv."""
    reports_dir = work_dir.resolve() / "reports"
    previews_dir = reports_dir / "previews"
    manifest_path = reports_dir / "manifest.csv"
    gallery_path = output_html.resolve() if output_html is not None else (reports_dir / "gallery.html")

    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifest not found ({manifest_path}). Run pipeline first.")

    with manifest_path.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise ValueError("The pipeline manifest contains 0 assets. Correct JP/EN Name folders and run the pipeline before exporting HTML.")

    jp_dir = jp_dir.resolve()
    sources = (discover_jp_textures(jp_dir, SERIF_RE) if module_label.lower() == "serif"
               else require_name_textures(jp_dir).values())
    jp_index = {p.name.casefold(): p for p in sources}

    def _resolve_jp_path(row: dict[str, str]) -> Path:
        name = row["filename"]
        return jp_index.get(name.casefold(), jp_dir / name)

    jp_ref_dir = reports_dir / "jp_ref"
    copied_count = 0

    if not embed_images:
        if jp_ref_dir.exists():
            shutil.rmtree(jp_ref_dir)
        jp_ref_dir.mkdir(parents=True, exist_ok=True)
        for row in rows:
            fname = row.get("filename", "")
            src = _resolve_jp_path(row)
            if fname and src.is_file():
                shutil.copy2(src, jp_ref_dir / fname)
                copied_count += 1

    gallery_items: list[dict[str, Any]] = []
    for row in rows:
        fname = row.get("filename", "")
        resolved_jp = _resolve_jp_path(row)
        jp_path = (jp_ref_dir / fname) if (not embed_images and fname and (jp_ref_dir / fname).is_file()) else resolved_jp
        item = dict(row)
        item["jp_path"] = str(jp_path)
        gallery_items.append(item)

    render_gallery_html(
        items=gallery_items,
        gallery_path=gallery_path,
        embed_images=embed_images,
        module_label=module_label,
    )

    if previews_dir.exists():
        shutil.rmtree(previews_dir)
    previews_dir.mkdir(parents=True, exist_ok=True)

    is_serif = (module_label or "").strip().lower() == "serif"
    recolor_entries: list[dict[str, Any]] = []
    padded_entries: list[dict[str, Any]] = []
    draft_entries: list[dict[str, Any]] = []
    exact_entries: list[dict[str, Any]] = []
    unmapped_entries: list[dict[str, Any]] = []
    special_entries: list[dict[str, Any]] = []

    for row in rows:
        texture_id = row.get("unit_id") or row.get("texture_id", "")
        filename = row.get("filename", "")
        jp_path = _resolve_jp_path(row)
        name = row.get("unit_name") or f"(Unmapped: {row.get('unit_name_jp', '')})"
        padded = is_truthy(row.get("padded"))
        pad_offset = row.get("padding_offset", "")
        voice_en = (row.get("voice_en") or "").strip()
        variant = (row.get("variant") or "").strip()
        variant_tag = f" | {variant}" if variant else ""
        detail = f"ID {texture_id}{variant_tag} | {row.get('jp_dimensions', '')} | {name}"

        src_en = Path(row["source_en_path"]) if row.get("source_en_path") else None
        out_p = Path(row["output_path"]) if row.get("output_path") else None

        if padded and src_en and out_p and src_en.is_file() and out_p.is_file():
            kind = "Recolored + Padded" if row.get("bucket") == "NEEDS_RECOLOR" else "Same-style Padded"
            padded_entries.append(
                {
                    "title": f"Padded canvas | {filename}",
                    "detail": f"{detail} | {kind} ({pad_offset})",
                    "images": [("Original EN", src_en), ("Padded Output", out_p), ("JP target", jp_path)],
                }
            )

        bucket = row.get("bucket", "")
        if bucket == "NEEDS_RECOLOR" and src_en and out_p and src_en.is_file() and out_p.is_file():
            pad_tag = f" | Padded {pad_offset}" if padded else ""
            recolor_entries.append(
                {
                    "title": f"Recolor review | {filename}",
                    "detail": f"{detail} | {row.get('source_en_style', '')}->{row.get('target_style', '')}{pad_tag}",
                    "images": [("Original EN", src_en), ("Recolored EN", out_p), ("JP target", jp_path)],
                }
            )
        elif bucket == "EXACT_MATCH" and out_p and out_p.is_file():
            pad_tag = f" | Padded {pad_offset}" if padded else ""
            exact_entries.append(
                {
                    "title": f"Staged exact | {filename}",
                    "detail": f"{detail}{pad_tag}",
                    "images": [("Staged EN", out_p), ("JP target", jp_path)],
                }
            )
        elif (is_serif or bucket == "MISSING_MASTER") and is_truthy(row.get("draft_rendered")) and out_p and out_p.is_file():
            en_text = (row.get("target_text_en") or "").strip()
            extra_tag = f" | {en_text[:60]}" if (is_serif and en_text) else (f" | VA: {voice_en}" if voice_en else "")
            draft_entries.append(
                {
                    "title": f"Draft rendered | {filename}",
                    "detail": f"{detail} | {row.get('target_style', '')}{extra_tag}",
                    "images": [("Draft Rendered EN", out_p), ("JP target", jp_path)],
                }
            )
        elif bucket == "UNMAPPED_TEXT" and jp_path.is_file():
            unmapped_entries.append(
                {
                    "title": f"Unmapped serif | {filename}",
                    "detail": f"{detail} | {row.get('variant_label', '')}",
                    "images": [("JP serif source", jp_path)],
                }
            )
        elif bucket == "SPECIAL_STYLE_REVIEW" and jp_path.is_file():
            special_entries.append(
                {
                    "title": f"Special review | {filename}",
                    "detail": f"{detail} | {row.get('reason', '')}",
                    "images": [("JP texture", jp_path)],
                }
            )

    exact_entries.sort(key=lambda item: item["title"])
    exact_limit = 24
    if len(exact_entries) > exact_limit:
        step = (len(exact_entries) - 1) / (exact_limit - 1)
        exact_entries = [exact_entries[round(i * step)] for i in range(exact_limit)]

    sheets: dict[str, list[Path]] = {}
    if PIL_AVAILABLE:
        if is_serif:
            sheets["exact"] = write_contact_sheets(
                exact_entries, "exact_match_sample_sheet", previews_dir, images_per_entry=2, rows_per_sheet=5, stacked_wide=True
            )
            sheets["padded"] = write_contact_sheets(
                padded_entries, "padded_canvas_review_sheet", previews_dir, images_per_entry=3, rows_per_sheet=4, stacked_wide=True
            )
            sheets["draft"] = write_contact_sheets(
                draft_entries, "draft_rendered_sheet", previews_dir, images_per_entry=2, rows_per_sheet=5, stacked_wide=True
            )
            unmapped_sample = unmapped_entries[:40]
            sheets["unmapped"] = write_contact_sheets(
                unmapped_sample, "unmapped_serif_sheet", previews_dir, images_per_entry=1, rows_per_sheet=8, stacked_wide=True
            )
            sheets["special"] = write_contact_sheets(
                special_entries, "special_style_review_sheet", previews_dir, images_per_entry=1, rows_per_sheet=6, stacked_wide=True
            )
        else:
            sheets["recolor"] = write_contact_sheets(
                recolor_entries, "recolor_review_sheet", previews_dir, images_per_entry=3, rows_per_sheet=4
            )
            sheets["padded"] = write_contact_sheets(
                padded_entries, "padded_canvas_review_sheet", previews_dir, images_per_entry=3, rows_per_sheet=4
            )
            sheets["draft"] = write_contact_sheets(
                draft_entries, "draft_rendered_sheet", previews_dir, images_per_entry=2, rows_per_sheet=6
            )
            sheets["exact"] = write_contact_sheets(
                exact_entries, "exact_match_sample_sheet", previews_dir, images_per_entry=2, rows_per_sheet=8
            )
            sheets["special"] = write_contact_sheets(
                special_entries, "special_style_review_sheet", previews_dir, images_per_entry=1, rows_per_sheet=6
            )

    return {
        "gallery": gallery_path,
        "embed_images": embed_images,
        "jp_ref_copied": copied_count,
        "sheets": sheets,
    }
