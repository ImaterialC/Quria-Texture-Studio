"""Read-only Crunchyroll/Global vs freshly rendered Quria Name QC.

All generated assets and choices live under work_dir/reports/QC/. This module never
replaces active EN files; a proposed replacement is a *review decision*, not a promotion.
"""

from __future__ import annotations

import csv
import html
import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from quria import APP_BRANDING, __version__
from quria.core.config import QuriaConfig
from quria.core.database import STYLE_GOLDEN, STYLE_PINK, detect_known_collab_names, load_master_db
from quria.core.gallery import _rel_url, encode_png_data_uri
from quria.core.guards import ProtectedFolderGuard, ProtectedPathError, sha256_file
from quria.core.name_paths import name_root_issue
from quria.core.name_resolver import (
    NameResolver,
    contains_japanese_script,
    load_va_translation_map,
    translate_va_name,
)
from quria.core.recolor import PIL_AVAILABLE
from quria.core import typography
from quria.core.typography import render_draft_png, resolve_draft_font
from quria.modules.name.assets import (
    assert_reference_isolated, scan_en_name_tree, select_global_references,
)
from quria.modules.name.identity import format_draft_display_name, make_identity_resolver

QC_FIELDS = (
    "texture_id", "filename", "unit_name", "display_name", "voice_en",
    "target_style", "dimensions", "reference_path", "reference_origin", "active_en_path", "candidate_path",
    "status", "selection", "run_id", "reference_snapshot", "reference_sha256", "candidate_sha256",
    "alpha_iou_pct", "pixel_mae_pct", "reference_bounds", "candidate_bounds", "reference_palette",
)
CHOICES = ("KEEP", "PROPOSE_QURIA")


def _qc_root(config: QuriaConfig) -> Path:
    """Prevent a misconfigured work_dir from changing any active provenance folder."""
    assert_reference_isolated(config)
    qc_root = (config.work_path_for("name") / "reports" / "QC").resolve()
    active = config.active_en_path_for("name")
    if active is not None:
        for folder in (
            config.outputs.global_subdir, "Crunchyroll", config.outputs.manual_subdir,
            config.outputs.recolor_subdir, config.outputs.reimage_subdir,
        ):
            protected = (active / folder).resolve()
            if qc_root == protected or protected in qc_root.parents:
                raise ProtectedPathError(f"QC output must not be inside active provenance folder: {protected}")
    return qc_root


def _read_choices(path: Path) -> dict[int, str]:
    if not path.is_file():
        return {}
    with path.open("r", newline="", encoding="utf-8-sig") as stream:
        return {
            int(row["texture_id"]): row["selection"]
            for row in csv.DictReader(stream)
            if row.get("texture_id", "").isdigit() and row.get("selection") in CHOICES
        }


def _image_source(path: Path, html_path: Path, embed_images: bool) -> str:
    if embed_images:
        return encode_png_data_uri(path)
    return _rel_url(path, html_path.parent)


def measure_rgba(ref: Any, gen: Any) -> dict[str, Any]:
    """Shared full-precision metrics for two flattened RGBA images."""
    from PIL import ImageChops, ImageStat

    if ref.size != gen.size:
        raise ValueError("QC images must have identical dimensions")
    ref_mask, gen_mask = [im.getchannel("A").point(lambda x: 255 if x >= 128 else 0)
                          for im in (ref, gen)]
    intersection = ImageChops.multiply(ref_mask, gen_mask).histogram()[255]
    union = ImageChops.lighter(ref_mask, gen_mask).histogram()[255]
    diff = ImageChops.difference(ref.convert("RGBa"), gen.convert("RGBa"))
    return {
        "alpha_iou_pct": 100 * intersection / union if union else 100.0,
        "pixel_mae_pct": sum(ImageStat.Stat(diff).mean) / 4 / 255 * 100,
        "reference_bounds": ref_mask.getbbox(),
        "candidate_bounds": gen_mask.getbbox(),
    }


def measure_qc_pair(reference: Path, candidate: Path) -> dict[str, str]:
    """Preserve the existing QC manifest format."""
    from PIL import Image

    with Image.open(reference) as ref_im, Image.open(candidate) as gen_im:
        metrics = measure_rgba(ref_im.convert("RGBA"), gen_im.convert("RGBA"))
        return {k: f"{v:.3f}" if k.endswith("_pct") else str(v) for k, v in metrics.items()}


def render_qc_html(
    rows: list[dict[str, str]],
    gallery_path: Path,
    *,
    embed_images: bool = True,
    choices: Optional[dict[int, str]] = None,
) -> Path:
    """Build a portable, filterable, per-ID side-by-side official/Quria QC report."""
    choices = choices or {}
    cards: list[str] = []
    for row in rows:
        tex_id = row["texture_id"]
        name = row["display_name"] or row["unit_name"]
        status = row["status"]
        selection = choices.get(int(tex_id), row.get("selection", "KEEP"))
        search = f"{tex_id} {name} {row['voice_en']} {row['target_style']} {status}".lower()
        origin = row.get("reference_origin", "REPO_GLOBAL_FALLBACK")
        reference_label = "Original Global datamine" if origin == "EXTERNAL_GLOBAL" else "Repository Crunchyroll / Global (fallback; may be edited)"
        ref = Path(row.get("reference_snapshot") or row["reference_path"])
        candidate = Path(row["candidate_path"]) if row["candidate_path"] else None
        reference_src = _image_source(ref, gallery_path, embed_images) if ref.is_file() else ""
        candidate_src = (
            _image_source(candidate, gallery_path, embed_images)
            if candidate is not None and candidate.is_file() else ""
        )
        reference_img = (
            f'<img src="{html.escape(reference_src, quote=True)}" alt="Crunchyroll reference" loading="lazy">'
            if reference_src else '<p class="empty">Official image unavailable</p>'
        )
        candidate_img = (
            f'<img src="{html.escape(candidate_src, quote=True)}" alt="Quria candidate" loading="lazy">'
            if candidate_src else f'<p class="empty">Not generated: {html.escape(status)}</p>'
        )
        metrics = ""
        if row.get("alpha_iou_pct"):
            metrics = (
                '<p class="metrics">Alpha overlap (IoU): <strong>'
                + html.escape(row["alpha_iou_pct"]) + '%</strong> | Pixel MAE: <strong>'
                + html.escape(row["pixel_mae_pct"]) + '%</strong><br>Bounds (alpha ≥ 128): '
                + html.escape(row["reference_bounds"]) + ' → '
                + html.escape(row["candidate_bounds"]) + '</p>'
            )
        disabled = ' disabled' if not candidate_src else ""
        cards.append(
            f'<article class="card" data-id="{html.escape(tex_id)}" '
            f'data-search="{html.escape(search, quote=True)}" data-ready="{1 if candidate_src else 0}">'
            f'<div class="card-header"><strong>#{html.escape(tex_id)} — {html.escape(name)}</strong>'
            f'<span class="status">{html.escape(status)}</span></div>'
            f'<div class="meta">VA: {html.escape(row["voice_en"] or "(missing)")} '
            f'• Original palette: {html.escape(row.get("reference_palette", "UNKNOWN"))} '
            f'• Generated style: {html.escape(row["target_style"])} • {html.escape(row["dimensions"])}</div>'
            f'<div class="pair"><section><h3>{html.escape(reference_label)}</h3>'
            f'<div class="image">{reference_img}</div></section>'
            f'<section><h3>Quria (new rendering)</h3><div class="image">{candidate_img}</div></section></div>'
            f'{metrics}<div class="decision"><label>Decision: <select data-choice="{html.escape(tex_id)}"{disabled}>'
            f'<option value="KEEP"{" selected" if selection == "KEEP" else ""}>Keep official</option>'
            f'<option value="PROPOSE_QURIA"{" selected" if selection == "PROPOSE_QURIA" else ""}>Propose Quria replacement</option>'
            f'</select></label><small>Review only; no active files are modified.</small></div></article>'
        )

    prefix = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Quria Name QC — Official vs Quria</title>
<style>
:root{color-scheme:dark;font-family:system-ui,Segoe UI,sans-serif;background:#121925;color:#edf2fc}
body{margin:0 auto;max-width:1500px;padding:22px}
h1{color:#f4d189;margin:0}p{color:#b5bfd0}
.toolbar{display:flex;gap:14px;flex-wrap:wrap;margin:18px 0;align-items:center}
input,button,select{background:#202b3c;color:#f0f4fb;border:1px solid #536079;border-radius:7px;padding:9px}
input{width:min(460px,95%)}button{cursor:pointer;background:#493b20;border-color:#92713c}
#count{color:#f4d189}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,570px),1fr));gap:18px}
.card[hidden]{display:none}.card{background:#1c2533;border:1px solid #35445e;border-radius:12px;padding:14px}
.card-header{display:flex;justify-content:space-between;gap:12px}.status{font-size:12px;color:#f4d189}
.meta{margin:8px 0 14px;color:#b9c5d7;font-size:13px}
.pair{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:12px}
h3{font-size:13px;color:#e7c27f;margin:0 0 8px}
.image{min-height:132px;display:flex;align-items:center;justify-content:center;overflow:hidden;
background-color:#202b38;background-image:linear-gradient(45deg,#364253 25%,transparent 25%),linear-gradient(-45deg,#364253 25%,transparent 25%),linear-gradient(45deg,transparent 75%,#364253 75%),linear-gradient(-45deg,transparent 75%,#364253 75%);background-size:20px 20px;background-position:0 0,0 10px,10px -10px,-10px 0}
.image img{max-width:100%;height:auto;image-rendering:auto}.empty{padding:12px;text-align:center}
.decision{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-top:12px}
small{color:#a9b5c8}
</style></head><body>
<h1>Quria Name QC</h1><p>Original Global datamine (or repository Crunchyroll / Global fallback) vs fresh Quria Name + VA rendering for the SAME texture ID.
All choices are proposals. Export CSV for review; nothing is deleted or promoted.
Alpha overlap (IoU) uses alpha ≥ 128; higher means more silhouette overlap.
Pixel MAE uses premultiplied RGBA on the full canvas; lower means fewer pixel differences.
These are measurements, not aesthetic scores. Bounds are left, top, right, bottom (exclusive).</p>
<div class="toolbar"><input id="search" type="search" placeholder="Search ID, name, VA, style or status">
<label><input id="ready" type="checkbox" style="width:auto"> Rendered only</label>
<span id="count"></span><button id="export">Download QC selections CSV</button></div>
<div class="cards" id="cards">
"""
    suffix = """
</div><p>Generated by Quria v""" + html.escape(__version__) + """ — """ + html.escape(APP_BRANDING) + """</p>
<script>
const cards=[...document.querySelectorAll(".card")];
const search=document.getElementById("search"), ready=document.getElementById("ready");
function filter(){const q=search.value.trim().toLowerCase();let n=0;
for(const c of cards){const show=(!q||c.dataset.search.includes(q))&&(!ready.checked||c.dataset.ready==="1");
c.hidden=!show;if(show)n++}document.getElementById("count").textContent=n+" / "+cards.length+" shown"}
search.addEventListener("input",filter);ready.addEventListener("change",filter);filter();
document.getElementById("export").addEventListener("click",()=>{
const data=[["texture_id","selection"],...cards.map(c=>[c.dataset.id,c.querySelector("select").value])];
const csv=data.map(r=>r.map(v=>'"'+String(v).replace(/"/g,'""')+'"').join(",")).join("\\r\\n");
const blob=new Blob([csv],{type:"text/csv;charset=utf-8"}),url=URL.createObjectURL(blob);
const a=document.createElement("a");a.href=url;a.download="quria_qc_selections.csv";a.click();URL.revokeObjectURL(url)});
</script></body></html>"""
    gallery_path.parent.mkdir(parents=True, exist_ok=True)
    run_id = rows[0].get("run_id", "") if rows else ""
    run_info = ""
    if run_id and rows[0].get("reference_snapshot"):
        archive = Path(rows[0]["reference_snapshot"]).parent.parent
        archive_link = html.escape(_rel_url(archive / "qc.html", gallery_path.parent), quote=True)
        run_info = f'<p>Benchmark run: {html.escape(run_id)} | <a href="{archive_link}">Archived comparison</a></p>'
    if run_info:
        prefix = prefix.replace('<div class="toolbar">', run_info + '<div class="toolbar">', 1)
    gallery_path.write_text(prefix + "\n".join(cards) + suffix, encoding="utf-8")
    return gallery_path


def build_name_qc(
    config: QuriaConfig,
    resolved: dict[str, Optional[Path]],
    *,
    texture_ids: Optional[set[int]] = None,
    embed_images: bool = True,
) -> dict[str, Any]:
    """Render independent candidate images for existing official Name textures only."""
    en_dir = config.active_en_path_for("name")
    if en_dir is None or not en_dir.is_dir():
        raise FileNotFoundError(f"Active EN Name directory not found: {en_dir}")
    issue = name_root_issue(en_dir, (config.outputs.global_subdir, config.outputs.manual_subdir,
                                     config.outputs.recolor_subdir, config.outputs.reimage_subdir))
    if issue:
        raise ValueError(issue)
    master_db = resolved.get("master_db")
    if master_db is None or not master_db.is_file():
        raise FileNotFoundError(f"Master DB not found: {master_db}")
    if not PIL_AVAILABLE:
        raise RuntimeError("Name QC rendering requires Pillow")

    qc_root = _qc_root(config)
    manifest_path = qc_root / "qc_manifest.csv"
    gallery_path = qc_root / "qc.html"
    selection_path = qc_root / "selections.csv"
    guard = ProtectedFolderGuard(
        en_dir, global_subdir=config.outputs.global_subdir, manual_subdir=config.outputs.manual_subdir
    )
    for path in (qc_root, manifest_path, gallery_path, selection_path):
        guard.assert_run_writable(path)

    active, _, preferred_folders, collab_ids = scan_en_name_tree(
        en_dir, global_subdir=config.outputs.global_subdir,
        manual_subdir=config.outputs.manual_subdir, recolor_subdir=config.outputs.recolor_subdir,
        reimage_subdir=config.outputs.reimage_subdir,
        excluded_release_dirs=config.options.excluded_release_dirs,
        include_excluded=False,
    )
    resolver = NameResolver(
        overrides_path=config.name_overrides_path,
        names_dict_path=resolved.get("name_dict"),
        unit_names_path=resolved.get("unit_names"),
    )
    records, _, _ = load_master_db(
        db_path=master_db, resolver=resolver,
        known_collab_names=detect_known_collab_names(master_db, collab_ids, resolver),
        preferred_folder_map=preferred_folders, identity_fn=make_identity_resolver(resolver),
    )
    va_map = load_va_translation_map(resolved.get("va_dict"))
    references, reference_origin = select_global_references(config, active)
    selected = []
    for tex_id, assets in sorted(references.items()):
        if texture_ids is not None and tex_id not in texture_ids:
            continue
        official = [asset for asset in assets if asset.provenance == "Global"]
        if official:
            official.sort(key=lambda a: (not a.relative_path.casefold().startswith("crunchyroll/"), a.relative_path))
            selected.append((tex_id, official[0]))
    if not selected:
        raise ValueError(
            f"No matching official chara_name_<id>.png assets in selected reference source "
            f"({reference_origin}). Check the Global datamine or repository Global fallback and QC ID filter."
        )
    font = resolve_draft_font(config.font_file_path) if selected else None
    if selected and font is None:
        raise FileNotFoundError("No compatible bold font found for Name QC (set sources.font_path).")

    # Each run gets its own immutable evidence folder. Never overwrite earlier runs.
    runs_root = qc_root / "runs"
    guard.assert_run_writable(runs_root)
    if not runs_root.resolve().is_relative_to(qc_root):
        raise ProtectedPathError("QC history must remain inside its work directory.")
    runs_root.mkdir(parents=True, exist_ok=True)
    run_root = Path(tempfile.mkdtemp(prefix=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-"),
                                    dir=runs_root))
    run_id = run_root.name
    render_root = run_root / "Generated"
    reference_root = run_root / "Original"
    render_root.mkdir()
    reference_root.mkdir()
    choices = _read_choices(selection_path)
    rows: list[dict[str, str]] = []
    count = 0
    for tex_id, asset in selected:
        record = records.get(tex_id)
        display = format_draft_display_name(record) if record is not None else ""
        va = translate_va_name(record.voice_jp, va_map) if record is not None else ""
        status = "RENDERED"
        if tex_id in config.options.excluded_draft_ids:
            status = "EXCLUDED_ID"
        elif record is None:
            status = "MISSING_MASTER"
        elif record.mapping_status != "MAPPED" or contains_japanese_script(display):
            status = "UNMAPPED_NAME"
        elif record.target_style not in (STYLE_GOLDEN, STYLE_PINK):
            status = "UNSUPPORTED_STYLE"
        elif not va or contains_japanese_script(va.replace("・", "").replace("･", "")):
            status = "UNMAPPED_VA"
        candidate = render_root / asset.path.name
        snapshot = reference_root / asset.path.name
        shutil.copy2(asset.path, snapshot)
        if sha256_file(snapshot) != asset.sha256:
            raise RuntimeError(f"Reference changed during QC: {asset.path}")
        metrics = {}
        if status == "RENDERED":
            assert font is not None and record is not None
            render_draft_png(
                text=display, width=asset.width, height=asset.height,
                style=record.target_style, font_path=font, dst_path=candidate, va_text=va,
            )
            metrics = measure_qc_pair(snapshot, candidate)
            count += 1
        rows.append({
            "texture_id": str(tex_id),
            "filename": asset.path.name,
            "unit_name": record.unit_name if record else "",
            "display_name": display,
            "voice_en": va,
            "target_style": record.target_style if record else "",
            "dimensions": f"{asset.width}x{asset.height}",
            "reference_path": str(asset.path),
            "reference_origin": reference_origin,
            "active_en_path": str(active[tex_id][0].path) if active.get(tex_id) else "",
            "candidate_path": str(candidate) if status == "RENDERED" else "",
            "status": status,
            "selection": choices.get(tex_id, "KEEP") if status == "RENDERED" else "KEEP",
            "run_id": run_id,
            "reference_snapshot": str(snapshot),
            "reference_sha256": asset.sha256,
            "reference_palette": asset.palette,
            "candidate_sha256": sha256_file(candidate) if status == "RENDERED" else "",
            **metrics,
        })

    # Publish the completed archival report before updating the latest aliases.
    archived_manifest = run_root / "qc_manifest.csv"
    with archived_manifest.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=QC_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    render_qc_html(rows, run_root / "qc.html", embed_images=embed_images, choices=choices)
    metadata = {
        "run_id": run_id, "quria_version": __version__,
        "renderer_sha256": sha256_file(Path(typography.__file__)),
        "font": str(font), "font_sha256": sha256_file(font) if font else "",
        "master_db_sha256": sha256_file(master_db),
        "dictionary_sha256": {
            key: sha256_file(path) if path is not None and path.is_file() else ""
            for key, path in {
                "name_dict": resolved.get("name_dict"), "va_dict": resolved.get("va_dict"),
                "unit_names": resolved.get("unit_names"), "overrides": config.name_overrides_path,
            }.items()
        },
        "reference_origin": reference_origin, "total": len(rows), "rendered": count,
    }
    (run_root / "run.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    shutil.copy2(archived_manifest, manifest_path)
    render_qc_html(rows, gallery_path, embed_images=embed_images, choices=choices)

    return {
        "gallery": gallery_path,
        "manifest": manifest_path,
        "rows": rows,
        "rendered": count,
        "total": len(rows),
        "skipped": len(rows) - count,
        "embed_images": embed_images,
        "reference_origin": reference_origin,
        "run_id": run_id,
        "run_dir": run_root,
    }


def set_qc_selection(
    config: QuriaConfig,
    texture_id: int,
    selection: str,
    *,
    embed_images: Optional[bool] = None,
) -> Path:
    """Record a non-destructive decision. Does not mutate or promote an official PNG."""
    if selection not in CHOICES:
        raise ValueError(f"Unknown QC selection: {selection}")
    qc_root = _qc_root(config)
    manifest_path = qc_root / "qc_manifest.csv"
    if not manifest_path.is_file():
        raise FileNotFoundError("Generate Name QC before recording replacement proposals.")
    with manifest_path.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    row = next((r for r in rows if r.get("texture_id") == str(texture_id)), None)
    if row is None or (selection == "PROPOSE_QURIA" and row["status"] != "RENDERED"):
        raise ValueError("The selected ID has no approved QC comparison candidate.")
    path = qc_root / "selections.csv"
    choices = _read_choices(path)
    choices[texture_id] = selection
    temp = qc_root / "selections.tmp"
    with temp.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=("texture_id", "selection"))
        writer.writeheader()
        for key, choice in sorted(choices.items()):
            writer.writerow({"texture_id": key, "selection": choice})
    temp.replace(path)
    # Refresh static QC HTML so selections are visible upon reopening it.
    effective_embed = config.options.embed_gallery_images if embed_images is None else embed_images
    render_qc_html(rows, qc_root / "qc.html", embed_images=effective_embed, choices=choices)
    return path
