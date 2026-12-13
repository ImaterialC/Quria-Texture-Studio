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
from quria.core.name_paths import require_name_textures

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

    counts = Counter(str(item.get("bucket", "")) for item in items)
    padded_total = sum(1 for item in items if is_truthy(item.get("padded")))
    draft_total = sum(1 for item in items if is_truthy(item.get("draft_rendered")))
    unmapped_total = sum(
        1 for item in items if str(item.get("mapping_status", "")) == "UNMAPPED_JP_NAME"
    )

    cards_html: list[str] = []
    for item in items:
        bucket = str(item.get("bucket", ""))
        texture_id = str(item.get("texture_id", ""))
        unit_name = str(item.get("unit_name", ""))
        unit_name_jp = str(item.get("unit_name_jp", ""))
        folder_name = str(item.get("folder_name", ""))
        target_style = str(item.get("target_style", ""))
        jp_dims = str(item.get("jp_dimensions", ""))
        voice_en = str(item.get("voice_en", ""))
        mapping_status = str(item.get("mapping_status", ""))
        padded = is_truthy(item.get("padded"))
        pad_offset = str(item.get("padding_offset", ""))
        draft_rendered = is_truthy(item.get("draft_rendered"))
        reason = str(item.get("reason", ""))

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
            en_label = "EN Reference"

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

        is_unmapped = mapping_status == "UNMAPPED_JP_NAME"
        title_text = unit_name or (f"(Unmapped JP: {unit_name_jp})" if unit_name_jp else "(Unmapped)")
        search_text = (
            f"{texture_id} {unit_name} {unit_name_jp} {folder_name} "
            f"{bucket} {voice_en} {mapping_status} {'padded' if padded else ''}"
        ).lower()

        pad_badge = f' | Padded: <code>{html.escape(pad_offset)}</code>' if padded else ""
        va_badge = f' | VA: <code>{html.escape(voice_en)}</code>' if voice_en else ""
        unmapped_pill = '<span class="badge UNMAPPED">UNMAPPED JP</span>' if is_unmapped else ""

        cards_html.append(
            f"""
            <article class="card" data-bucket="{html.escape(bucket)}" data-padded="{'1' if padded else '0'}" data-draft="{'1' if draft_rendered else '0'}" data-unmapped="{'1' if is_unmapped else '0'}" data-search="{html.escape(search_text)}">
              <header>
                <span class="badge {html.escape(bucket)}">{html.escape("NONE" if bucket == "SPECIAL_STYLE_REVIEW" else bucket)}</span>
                {unmapped_pill}
                <strong>{html.escape(texture_id)}</strong> &mdash; {html.escape(title_text)}
              </header>
              <div class="meta">
                Folder: <code>{html.escape(folder_name)}</code> |
                Style: <code class="style-{html.escape(target_style)}">{html.escape(target_style)}</code> |
                Size: <code>{html.escape(jp_dims)}</code>{pad_badge}{va_badge}
              </div>
              <div class="compare">
                <figure>
                  <figcaption>JP Datamine</figcaption>
                  <div class="checker">{jp_img_html}</div>
                </figure>
                <figure>
                  <figcaption>{html.escape(en_label)}</figcaption>
                  <div class="checker">{en_img_html}</div>
                </figure>
              </div>
              <p class="reason">{html.escape(reason)}</p>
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
  .toolbar input {{ background: var(--surface); color: var(--text); border: 1px solid var(--border); border-radius: 7px; padding: 7px 11px; min-width: 260px; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(460px, 1fr)); gap: 14px; }}
  .card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 13px; }}
  .card.hidden {{ display: none; }}
  .meta {{ font-size: 0.83rem; color: var(--muted); margin: 6px 0 10px; }}
  .meta code {{ color: #dbe7fb; }}
  .style-GOLDEN {{ color: var(--gold) !important; font-weight: 600; }}
  .style-PINK {{ color: var(--pink) !important; font-weight: 600; }}
  .compare {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }}
  figure {{ margin: 0; }}
  figcaption {{ font-size: 0.77rem; color: var(--muted); margin-bottom: 4px; }}
  .checker {{ min-height: 78px; display: flex; align-items: center; justify-content: center; border-radius: 7px; padding: 6px;
    background-image: linear-gradient(45deg, #272f3d 25%, transparent 25%), linear-gradient(-45deg, #272f3d 25%, transparent 25%),
      linear-gradient(45deg, transparent 75%, #272f3d 75%), linear-gradient(-45deg, transparent 75%, #272f3d 75%);
    background-size: 16px 16px; background-position: 0 0, 0 8px, 8px -8px, -8px 0; background-color: #1c222e; }}
  .checker img {{ max-width: 100%; height: auto; }}
  .empty {{ color: #64748b; font-size: 0.83rem; }}
  .reason {{ font-size: 0.81rem; color: #cbd5e1; margin: 9px 0 0; }}
  .badge {{ display: inline-block; padding: 2px 7px; border-radius: 5px; font-size: 0.71rem; font-weight: 700; margin-right: 5px; }}
  .EXISTING {{ background: #1e3a5f; color: #93c5fd; }}
  .EXACT_MATCH {{ background: #14532d; color: #86efac; }}
  .NEEDS_RECOLOR {{ background: #5c3a0d; color: var(--gold); }}
  .MISSING_MASTER {{ background: #4c1d59; color: #f5b8db; }}
  .SPECIAL_STYLE_REVIEW {{ background: #7f1d1d; color: #fca5a5; }}
  .UNMAPPED {{ background: #7c2d12; color: #fdba74; }}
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
    <button data-filter="EXACT_MATCH">Exact Match ({counts['EXACT_MATCH']})</button>
    <button data-filter="NEEDS_RECOLOR">Needs Recolor ({counts['NEEDS_RECOLOR']})</button>
    <button data-filter="PADDED">Padded ({padded_total})</button>
    <button data-filter="DRAFT_RENDERED">Draft Rendered ({draft_total})</button>
    <button data-filter="MISSING_MASTER">Missing Master ({counts['MISSING_MASTER']})</button>
    <button data-filter="UNMAPPED_JP">Unmapped JP ({unmapped_total})</button>
    <button data-filter="SPECIAL_STYLE_REVIEW">None / skipped ({counts['SPECIAL_STYLE_REVIEW']})</button>
    <button data-filter="EXISTING">Existing ({counts['EXISTING']})</button>
    <input id="search" type="search" placeholder="Filter by ID, EN/JP name, VA, or folder...">
  </div>
  <main class="grid" id="grid">
    {''.join(cards_html)}
  </main>
  <footer>Generated by {html.escape(APP_BRANDING)} (v{html.escape(__version__)}) &bull; {html.escape(mode_badge)}</footer>
<script>
  let activeFilter = 'ALL';
  const buttons = document.querySelectorAll('.toolbar button');
  const searchInput = document.getElementById('search');
  const cards = document.querySelectorAll('.card');
  function applyFilters() {{
    const q = searchInput.value.trim().toLowerCase();
    cards.forEach(card => {{
      let matchBucket = activeFilter === 'ALL' || card.dataset.bucket === activeFilter;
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
) -> list[Path]:
    """Render checkerboard PNG contact sheets grouped by review bucket."""
    if not PIL_AVAILABLE:
        raise RuntimeError("Pillow is required to build contact sheets. Install with: pip install Pillow")

    previews_dir.mkdir(parents=True, exist_ok=True)
    columns = 3
    card_width = 540
    card_height = 228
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
            draw.text((x + 12, y + 9), str(entry["title"])[:76], font=title_font, fill=(244, 200, 106))
            detail = str(entry.get("detail", ""))
            if detail:
                draw.text((x + 12, y + 31), detail[:106], font=detail_font, fill=(185, 197, 213))

            image_entries = list(entry.get("images", []))
            if not image_entries:
                draw.text((x + 12, y + 104), "No visual items to display.", font=label_font, fill=(185, 197, 213))
                continue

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
    name_sources = ({path.name.casefold(): path for path in require_name_textures(jp_dir).values()}
                    if module_label == "Name" else {})
    def source_for(filename: str) -> Path:
        return name_sources.get(filename.casefold(), jp_dir / filename)
    jp_ref_dir = reports_dir / "jp_ref"
    copied_count = 0

    if not embed_images:
        if jp_ref_dir.exists():
            shutil.rmtree(jp_ref_dir)
        jp_ref_dir.mkdir(parents=True, exist_ok=True)
        for row in rows:
            fname = row.get("filename", "")
            src = source_for(fname)
            if fname and src.is_file():
                shutil.copy2(src, jp_ref_dir / fname)
                copied_count += 1

    gallery_items: list[dict[str, Any]] = []
    for row in rows:
        fname = row.get("filename", "")
        jp_path = (jp_ref_dir / fname) if (not embed_images and (jp_ref_dir / fname).is_file()) else source_for(fname)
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

    recolor_entries: list[dict[str, Any]] = []
    padded_entries: list[dict[str, Any]] = []
    draft_entries: list[dict[str, Any]] = []
    exact_entries: list[dict[str, Any]] = []
    special_entries: list[dict[str, Any]] = []

    for row in rows:
        texture_id = row.get("texture_id", "")
        filename = row.get("filename", "")
        jp_path = source_for(filename)
        name = row.get("unit_name") or f"(Unmapped: {row.get('unit_name_jp', '')})"
        padded = is_truthy(row.get("padded"))
        pad_offset = row.get("padding_offset", "")
        voice_en = (row.get("voice_en") or "").strip()
        detail = f"ID {texture_id} | {row.get('jp_dimensions', '')} | {name}"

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
        elif bucket == "MISSING_MASTER" and is_truthy(row.get("draft_rendered")) and out_p and out_p.is_file():
            va_tag = f" | VA: {voice_en}" if voice_en else ""
            draft_entries.append(
                {
                    "title": f"Draft rendered | {filename}",
                    "detail": f"{detail} | {row.get('target_style', '')}{va_tag}",
                    "images": [("Draft Rendered EN", out_p), ("JP target", jp_path)],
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
