"""NameTextureModule: Round 6A Nameplate localization pipeline with pure 4-folder provenance.

Staging & Provenance Contract:
  - Automated `run`:
      * NEVER mutates `Global/`, `Manual/`, `Re_Color/`, or `Re_Image/`.
      * Stages verified EXACT_MATCH clones & padded canvases in `work_dir/Staged_Exact_Match/<Character>/`.
      * Stages 2D LUT recolors in `work_dir/Needs_Review_Recolored/<Character>/`.
      * Copies missing-master JP references into `work_dir/reports/Missing_Masters/<Character>/`.
      * Renders Round 6A drafts into `work_dir/reports/Draft_Rendered/<Character>/`
        (strictly excluding `1185` Karin and ANY `UNMAPPED_JP_NAME` unit).
  - Explicit `promote`:
      * `Staged_Exact_Match/`      -> `Global/<Character>/` (STRICT ADD-ONLY; refuses overwrite/delete)
      * `Needs_Review_Recolored/`  -> `Re_Color/<Character>/` (+ optional alt fan-out to `Re_Color/`)
      * `reports/Draft_Rendered/`  -> `Re_Image/<Character>/` (+ optional alt fan-out to `Re_Image/`)
      * `Manual/`                  -> STRICTLY READ-ONLY across all operations.
"""

from __future__ import annotations

import csv
import shutil
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from quria import APP_BRANDING
from quria.core.config import PreflightReport, QuriaConfig, run_preflight
from quria.core.database import (
    DatabaseSchemaInfo,
    STYLE_GOLDEN,
    STYLE_PINK,
    STYLE_UNKNOWN,
    UnitRecord,
    detect_known_collab_names,
    load_master_db,
)
from quria.core.fetcher import AssetFetcher
from quria.core.name_paths import name_root_issue, require_name_textures
from quria.core.module_paths import resolve_jp_module
from quria.core.gallery import build_previews_from_manifest, render_gallery_html
from quria.core.guards import ProtectedFolderGuard, ProtectedPathError, ensure_safe_subdirs, sha256_file
from quria.core.name_resolver import (
    NameResolver,
    contains_japanese_script,
    load_va_translation_map,
    translate_va_name,
    voices_conflict,
)
from quria.core.plugin import (
    BUCKET_EXACT_MATCH,
    BUCKET_EXISTING,
    BUCKET_MISSING_MASTER,
    BUCKET_NEEDS_RECOLOR,
    BUCKET_SPECIAL_STYLE,
    PromoteResult,
    RunResult,
    TextureModule,
    TriageDecision,
)
from quria.core.recolor import (
    PIL_AVAILABLE,
    PaletteCalibration,
    calibrate_recolor_profile,
    can_pad_canvas,
    classify_png_palette,
    pad_png_canvas,
    read_png_dimensions,
    recolor_png,
)
from quria.core.typography import render_draft_png, resolve_draft_font
from quria.core.validator import ValidationSummary, validate_name_run
from quria.modules.name.assets import (
    build_template_index,
    filter_voice_compatible_templates,
    parse_texture_id,
    pick_best_template,
    scan_en_name_tree,
    select_global_references,
    assert_reference_isolated,
)
from quria.modules.name.identity import format_draft_display_name, make_identity_resolver


def _clean_directory(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)


def _write_reports(
    decisions: list[TriageDecision],
    work_dir: Path,
    profile_mismatches: list[dict[str, Any]],
    calibration: PaletteCalibration,
    schema_info: DatabaseSchemaInfo,
    apply_stage: bool,
    jp_hash_groups: dict[str, list[int]],
    excluded_draft_ids: set[int],
    embed_images: bool,
    draft_font_used: Optional[Path] = None,
) -> dict[str, Path]:
    """Write manifest.csv, missing_masters.csv, special_style_review.csv, unmapped_names.csv, coverage MD, and gallery.html."""
    reports_dir = work_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    manifest_path = reports_dir / "manifest.csv"
    missing_path = reports_dir / "missing_masters.csv"
    special_path = reports_dir / "special_style_review.csv"
    unmapped_path = reports_dir / "unmapped_names.csv"
    coverage_path = reports_dir / "name_coverage_report.md"
    gallery_path = reports_dir / "gallery.html"

    manifest_fields = [
        "texture_id",
        "filename",
        "bucket",
        "unit_name",
        "unit_name_jp",
        "base_character",
        "folder_name",
        "rarity",
        "target_style",
        "jp_dimensions",
        "jp_palette",
        "jp_sha256",
        "identical_jp_ids",
        "mapping_status",
        "name_source",
        "unmapped_tokens",
        "profile_status",
        "source_en_path",
        "active_en_path",
        "reference_origin",
        "source_en_style",
        "source_en_voice_jp",
        "output_path",
        "applied",
        "recolored",
        "draft_rendered",
        "padded",
        "padding_offset",
        "voice_jp",
        "voice_en",
        "missing_master_path",
        "in_excluded_dir",
        "reason",
    ]
    with manifest_path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=manifest_fields)
        writer.writeheader()
        for dec in decisions:
            siblings = [str(i) for i in jp_hash_groups.get(dec.jp_sha256, []) if i != dec.texture_id]
            writer.writerow(
                {
                    "texture_id": dec.texture_id,
                    "filename": dec.filename,
                    "bucket": dec.bucket,
                    "unit_name": dec.unit_name,
                    "unit_name_jp": dec.unit_name_jp,
                    "base_character": dec.base_character,
                    "folder_name": dec.folder_name,
                    "rarity": "" if dec.rarity is None else dec.rarity,
                    "target_style": dec.target_style,
                    "jp_dimensions": dec.jp_dimensions,
                    "jp_palette": dec.jp_palette,
                    "jp_sha256": dec.jp_sha256,
                    "identical_jp_ids": ";".join(siblings),
                    "mapping_status": dec.mapping_status,
                    "name_source": dec.name_source,
                    "unmapped_tokens": ";".join(dec.unmapped_tokens),
                    "profile_status": dec.profile_status,
                    "source_en_path": str(dec.source_en_path) if dec.source_en_path else "",
                    "active_en_path": str(dec.active_en_path) if dec.active_en_path else "",
                    "reference_origin": dec.reference_origin,
                    "source_en_style": dec.source_en_style,
                    "source_en_voice_jp": dec.source_en_voice_jp,
                    "output_path": str(dec.output_path) if dec.output_path else "",
                    "applied": dec.applied,
                    "recolored": dec.recolored,
                    "draft_rendered": dec.draft_rendered,
                    "padded": dec.padded,
                    "padding_offset": dec.padding_offset,
                    "voice_jp": dec.voice_jp,
                    "voice_en": dec.voice_en,
                    "missing_master_path": str(dec.missing_master_path) if dec.missing_master_path else "",
                    "in_excluded_dir": dec.in_excluded_dir,
                    "reason": dec.reason,
                }
            )

    # Grouped missing_masters.csv
    grouped_missing: dict[tuple[str, str, str, str], list[TriageDecision]] = defaultdict(list)
    for dec in decisions:
        if dec.bucket == BUCKET_MISSING_MASTER:
            key = (dec.folder_name, dec.base_character or dec.unit_name, dec.target_style, dec.jp_dimensions)
            grouped_missing[key].append(dec)

    with missing_path.open("w", newline="", encoding="utf-8-sig") as stream:
        fields = [
            "folder_name",
            "base_character",
            "sample_unit_name_jp",
            "voice_en",
            "target_style",
            "jp_dimensions",
            "alt_count",
            "texture_ids",
            "sample_filename",
            "draft_rendered",
        ]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for (folder, char_name, style, dims), group in sorted(
            grouped_missing.items(), key=lambda item: (-len(item[1]), item[0][0], item[0][1])
        ):
            writer.writerow(
                {
                    "folder_name": folder,
                    "base_character": char_name,
                    "sample_unit_name_jp": group[0].unit_name_jp,
                    "voice_en": group[0].voice_en,
                    "target_style": style,
                    "jp_dimensions": dims,
                    "alt_count": len(group),
                    "texture_ids": ";".join(str(d.texture_id) for d in group),
                    "sample_filename": group[0].filename,
                    "draft_rendered": any(d.draft_rendered for d in group),
                }
            )

    # special_style_review.csv
    special_items = [d for d in decisions if d.bucket == BUCKET_SPECIAL_STYLE]
    with special_path.open("w", newline="", encoding="utf-8-sig") as stream:
        fields = [
            "texture_id",
            "filename",
            "unit_name",
            "unit_name_jp",
            "mapping_status",
            "folder_name",
            "target_style",
            "jp_dimensions",
            "jp_palette",
            "source_en_path",
            "reason",
        ]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for dec in special_items:
            writer.writerow(
                {
                    "texture_id": dec.texture_id,
                    "filename": dec.filename,
                    "unit_name": dec.unit_name,
                    "unit_name_jp": dec.unit_name_jp,
                    "mapping_status": dec.mapping_status,
                    "folder_name": dec.folder_name,
                    "target_style": dec.target_style,
                    "jp_dimensions": dec.jp_dimensions,
                    "jp_palette": dec.jp_palette,
                    "source_en_path": str(dec.source_en_path) if dec.source_en_path else "",
                    "reason": dec.reason,
                }
            )

    # unmapped_names.csv (guardrail report for raw Cygames JP CDN DBs)
    unmapped_items = [d for d in decisions if d.mapping_status == "UNMAPPED_JP_NAME"]
    with unmapped_path.open("w", newline="", encoding="utf-8-sig") as stream:
        fields = ["texture_id", "filename", "unit_name_jp", "unmapped_tokens", "voice_jp", "voice_en", "target_style"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for dec in unmapped_items:
            writer.writerow(
                {
                    "texture_id": dec.texture_id,
                    "filename": dec.filename,
                    "unit_name_jp": dec.unit_name_jp,
                    "unmapped_tokens": ";".join(dec.unmapped_tokens),
                    "voice_jp": dec.voice_jp,
                    "voice_en": dec.voice_en,
                    "target_style": dec.target_style,
                }
            )

    # name_coverage_report.md
    counts = Counter(d.bucket for d in decisions)
    applied_count = sum(1 for d in decisions if d.applied)
    recolored_count = sum(1 for d in decisions if d.recolored)
    draft_count = sum(1 for d in decisions if d.draft_rendered)
    padded_exact_count = sum(1 for d in decisions if d.bucket == BUCKET_EXACT_MATCH and d.padded)
    padded_recolor_count = sum(1 for d in decisions if d.bucket == BUCKET_NEEDS_RECOLOR and d.padded)
    missing_copied_count = sum(1 for d in decisions if d.missing_master_path is not None)
    excluded_dir_count = sum(1 for d in decisions if d.in_excluded_dir)

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    excluded_label = ", ".join(str(i) for i in sorted(excluded_draft_ids)) if excluded_draft_ids else "none"
    lines = [
        f"# {APP_BRANDING} — Name Coverage Report",
        "",
        f"- Generated: `{timestamp}`",
        f"- Mode: `{'STAGE-EXACT' if apply_stage else 'DRY-RUN'}` (Active EN folders `Global/`, `Manual/`, `Re_Color/`, `Re_Image/` untouched during `run`)",
        f"- Detected DB Schema: `{schema_info.schema_kind}`",
        f"- Pillow available: `{PIL_AVAILABLE}`",
        f"- Total JP datamined textures scanned: **{len(decisions)}**",
        f"- Active EN already installed: **{sum(d.active_en_path is not None for d in decisions)}**",
        f"- Reference provenance: **{', '.join(sorted({d.reference_origin for d in decisions if d.reference_origin})) or 'none'}**",
        (
            f"- Recolor 2D `(V, S)` LUT (`{calibration.v_bins}x{calibration.s_bins}`): "
            f"**{calibration.aligned_pair_count}/{calibration.pair_count}** pixel-aligned `Global/` pairs "
            f"(populated bins: P->G `{calibration.populated_p2g_bins}`, G->P `{calibration.populated_g2p_bins}`)"
        ),
        (
            f"- Canvas padding (`256x128 -> 512x128` at `(128, 0)`): "
            f"**{padded_exact_count + padded_recolor_count}** total "
            f"({padded_exact_count} same-style in `Staged_Exact_Match/`, {padded_recolor_count} recolored in `Needs_Review_Recolored/`)"
        ),
        (
            f"- Draft renderer: **{draft_count}** rendered into `reports/Draft_Rendered/` "
            f"(excluded IDs: `{excluded_label}`; font: `{draft_font_used.name if draft_font_used else 'none'}`)"
        ),
        f"- Unmapped JP guardrail hits: **{len(unmapped_items)}** (see `unmapped_names.csv`)",
        "",
        "## Triage Summary",
        "",
        "| Bucket | Count | Action / Destination |",
        "|---|---:|---|",
        f"| `{BUCKET_EXISTING}` | {counts[BUCKET_EXISTING]} | Preserved untouched in active EN Name tree |",
        f"| `{BUCKET_EXACT_MATCH}` | {counts[BUCKET_EXACT_MATCH]} | Staged in `Staged_Exact_Match/<Character>/` ({applied_count} written; {padded_exact_count} padded) -> promote add-only to `Global/` |",
        f"| `{BUCKET_NEEDS_RECOLOR}` | {counts[BUCKET_NEEDS_RECOLOR]} | 2D LUT recolor in `Needs_Review_Recolored/<Character>/` ({recolored_count} generated; {padded_recolor_count} padded) -> promote to `Re_Color/` |",
        f"| `{BUCKET_MISSING_MASTER}` | {counts[BUCKET_MISSING_MASTER]} | Copied to `reports/Missing_Masters/` ({missing_copied_count}) & drafts in `reports/Draft_Rendered/` ({draft_count}) -> promote to `Re_Image/` |",
        f"| `{BUCKET_SPECIAL_STYLE}` | {counts[BUCKET_SPECIAL_STYLE]} | Logged in `special_style_review.csv` ({len(unmapped_items)} unmapped JP) |",
        "",
        "## Notes",
        "",
        f"- Release-excluded dir parity: **{excluded_dir_count}** datamined IDs exist only in excluded folders.",
        f"- Calibrated HSV centers: PINK=({calibration.pink_hue:.1f} deg, S={calibration.pink_sat:.2f}, V={calibration.pink_val:.2f}); GOLDEN=({calibration.gold_hue:.1f} deg, S={calibration.gold_sat:.2f}, V={calibration.gold_val:.2f}).",
        "",
        "## unit_profile Cross-Check Mismatches",
        "",
    ]
    if profile_mismatches:
        for item in profile_mismatches:
            lines.append(
                f"- Texture `{item['texture_id']}` (unit `{item['unit_id']}`): "
                f"`unit_data` = `{item['unit_name']}` / `{item['unit_name_jp']}`; "
                f"`unit_profile` = `{item['profile_unit_name']}` / `{item['profile_unit_name_jp']}`"
            )
    else:
        lines.append("- None.")
    coverage_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Portable gallery.html (Base64 embedded by default)
    gallery_items = [
        {
            "texture_id": d.texture_id,
            "filename": d.filename,
            "bucket": d.bucket,
            "unit_name": d.unit_name,
            "unit_name_jp": d.unit_name_jp,
            "folder_name": d.folder_name,
            "target_style": d.target_style,
            "jp_dimensions": d.jp_dimensions,
            "voice_en": d.voice_en,
            "mapping_status": d.mapping_status,
            "padded": d.padded,
            "padding_offset": d.padding_offset,
            "draft_rendered": d.draft_rendered,
            "reason": d.reason,
            "jp_path": str(d.jp_path),
            "output_path": str(d.output_path) if d.output_path else "",
            "source_en_path": str(d.source_en_path) if d.source_en_path else "",
            "active_en_path": str(d.active_en_path) if d.active_en_path else "",
            "reference_origin": d.reference_origin,
        }
        for d in decisions
    ]
    render_gallery_html(
        items=gallery_items,
        gallery_path=gallery_path,
        embed_images=embed_images,
        module_label="Name",
        schema_label=schema_info.schema_kind,
    )

    return {
        "manifest": manifest_path,
        "missing_masters": missing_path,
        "special_review": special_path,
        "unmapped_names": unmapped_path,
        "coverage_report": coverage_path,
        "gallery": gallery_path,
    }


class NameTextureModule(TextureModule):
    """Active Nameplate (`chara_name_*.png`) localization module."""

    module_id = "name"
    display_name = "Name (Gacha Nameplates)"
    description = "Localizes chara_name_<id>.png gacha nameplates with 2D LUT recoloring, Round 6A drafts, and pure 4-folder provenance."
    is_implemented = True
    status_label = "ACTIVE"
    filename_pattern = r"^chara_name_(\d+)\.png$"

    def preflight(self, config: QuriaConfig) -> PreflightReport:
        return run_preflight(config, module_id="name")

    def _resolve_inputs(
        self,
        config: QuriaConfig,
        allow_network: bool = True,
        *,
        require_jp: bool = True,
    ) -> dict[str, Optional[Path]]:
        assert_reference_isolated(config)
        work_dir = config.work_path_for("name")
        fetcher = AssetFetcher(cache_dir=work_dir / "cache")
        base_dir = config.base_dir

        db_res = fetcher.resolve_file(
            config.sources.master_db, base_dir, "master.db", required=True, allow_network=allow_network
        )
        jp_res = fetcher.resolve_directory(
            config.jp_source_for("name"), base_dir, "jp_name_textures", required=True, allow_network=allow_network
        ) if require_jp else None
        names_res = fetcher.resolve_file(
            config.sources.name_dictionary, base_dir, "1_Names.txt", required=False, allow_network=allow_network
        )
        va_res = fetcher.resolve_file(
            config.sources.va_dictionary, base_dir, "2_Voice Actress.txt", required=False, allow_network=allow_network
        )
        unit_fb_res = fetcher.resolve_file(
            config.sources.unit_names_fallback, base_dir, "unit_names.txt", required=False, allow_network=allow_network
        )
        assert db_res is not None and (jp_res is not None or not require_jp)
        return {
            "master_db": db_res.path,
            "jp_dir": resolve_jp_module(jp_res.path, "name") if jp_res else None,
            "name_dict": names_res.path if names_res else None,
            "va_dict": va_res.path if va_res else None,
            "unit_names": unit_fb_res.path if unit_fb_res else None,
        }

    def run(
        self,
        config: QuriaConfig,
        *,
        apply_stage: bool = False,
        recolor: bool = False,
        render_drafts: Optional[bool] = None,
        embed_images: Optional[bool] = None,
        allow_network: bool = True,
    ) -> RunResult:
        en_dir = config.active_en_path_for("name")
        if en_dir is None or not en_dir.is_dir():
            raise FileNotFoundError(
                f"Active EN Name directory not configured or moved/missing: {en_dir}. "
                "Update outputs.active_en_dir in config.json."
            )

        out_cfg = config.outputs
        ensure_safe_subdirs(
            en_dir,
            (out_cfg.global_subdir, out_cfg.manual_subdir, out_cfg.recolor_subdir, out_cfg.reimage_subdir),
        )
        guard = ProtectedFolderGuard(
            en_dir,
            global_subdir=out_cfg.global_subdir,
            manual_subdir=out_cfg.manual_subdir,
        )
        pre_snapshots = guard.capture_protected_snapshots()

        resolved = self._resolve_inputs(config, allow_network=allow_network)
        master_db = resolved["master_db"]
        jp_dir = resolved["jp_dir"]
        assert master_db is not None and jp_dir is not None

        issue = name_root_issue(en_dir, (out_cfg.global_subdir, out_cfg.manual_subdir, out_cfg.recolor_subdir, out_cfg.reimage_subdir))
        if issue:
            raise ValueError(issue)
        jp_files = sorted(require_name_textures(jp_dir).items())

        work_dir = config.work_path_for("name")
        reports_dir = work_dir / "reports"
        staged_exact_root = work_dir / "Staged_Exact_Match"
        recolor_root = work_dir / "Needs_Review_Recolored"
        missing_masters_root = reports_dir / "Missing_Masters"
        draft_root = reports_dir / "Draft_Rendered"

        effective_render_drafts = bool(recolor) if render_drafts is None else bool(render_drafts)
        effective_embed = (
            config.options.embed_gallery_images if embed_images is None else bool(embed_images)
        )
        excluded_draft_set = {int(i) for i in config.options.excluded_draft_ids}

        if recolor and not PIL_AVAILABLE:
            raise RuntimeError("--recolor requires Pillow. Install with: pip install Pillow")
        if config.options.pad_canvas and apply_stage and not PIL_AVAILABLE:
            raise RuntimeError("Canvas padding with --apply requires Pillow. Install with: pip install Pillow")

        resolved_font: Optional[Path] = None
        if effective_render_drafts:
            if not PIL_AVAILABLE:
                raise RuntimeError("--render-drafts requires Pillow. Install with: pip install Pillow")
            resolved_font = resolve_draft_font(config.font_file_path)
            if resolved_font is None:
                raise FileNotFoundError(
                    "Could not locate DejaVuSans-Bold, LiberationSans-Bold, or Arial Bold. "
                    "Specify a font explicitly via sources.font_path or --font."
                )

        # Clean staging/report directories inside work_dir (NEVER touching active_en_dir)
        for p in (staged_exact_root, recolor_root, missing_masters_root, draft_root):
            guard.assert_run_writable(p)
        if apply_stage or config.reference_audit:
            _clean_directory(staged_exact_root)
        if recolor or config.reference_audit:
            _clean_directory(recolor_root)
        _clean_directory(missing_masters_root)
        _clean_directory(draft_root)

        active_by_id, excluded_ids, preferred_folder_map, collab_texture_ids = scan_en_name_tree(
            en_root=en_dir,
            global_subdir=out_cfg.global_subdir,
            manual_subdir=out_cfg.manual_subdir,
            recolor_subdir=out_cfg.recolor_subdir,
            reimage_subdir=out_cfg.reimage_subdir,
            excluded_release_dirs=config.options.excluded_release_dirs,
            include_excluded=config.options.include_excluded_dirs,
        )

        name_resolver = NameResolver(
            overrides_path=config.name_overrides_path,
            names_dict_path=resolved["name_dict"],
            unit_names_path=resolved["unit_names"],
        )
        identity_fn = make_identity_resolver(name_resolver)
        known_collab_names = detect_known_collab_names(master_db, collab_texture_ids, name_resolver)
        db_records, profile_mismatches, schema_info = load_master_db(
            db_path=master_db,
            resolver=name_resolver,
            known_collab_names=known_collab_names,
            preferred_folder_map=preferred_folder_map,
            identity_fn=identity_fn,
        )
        reference_by_id, reference_origin = select_global_references(config, active_by_id)
        # Use original Global (or repository Global fallback) rather than generated/manual assets.
        use_global_only = True
        templates_by_char = build_template_index(reference_by_id, db_records, observed_palette=True)
        calibration = calibrate_recolor_profile(templates_by_char)
        va_map = load_va_translation_map(resolved["va_dict"])

        jp_hash_groups: dict[str, list[int]] = defaultdict(list)
        jp_meta_cache: dict[int, tuple[int, int, str, str]] = {}
        for tex_id, jp_path in jp_files:
            w, h = read_png_dimensions(jp_path)
            digest = sha256_file(jp_path)
            pal, _, _ = classify_png_palette(jp_path)
            jp_hash_groups[digest].append(tex_id)
            jp_meta_cache[tex_id] = (w, h, digest, pal)

        decisions: list[TriageDecision] = []

        for tex_id, jp_path in jp_files:
            jp_w, jp_h, jp_sha, jp_pal = jp_meta_cache[tex_id]
            jp_dims = f"{jp_w}x{jp_h}"
            record = db_records.get(tex_id)
            in_excl = tex_id in excluded_ids

            if record is None:
                decisions.append(
                    TriageDecision(
                        texture_id=tex_id,
                        filename=jp_path.name,
                        jp_path=jp_path,
                        jp_dimensions=jp_dims,
                        jp_palette=jp_pal,
                        jp_sha256=jp_sha,
                        unit_name="",
                        unit_name_jp="",
                        base_character="",
                        folder_name="Unknown",
                        rarity=None,
                        target_style=STYLE_UNKNOWN,
                        mapping_status="NO_METADATA",
                        profile_status="NOT_CHECKED",
                        bucket=BUCKET_SPECIAL_STYLE,
                        reason="Texture ID not found in master.db unit_data.",
                        in_excluded_dir=in_excl,
                    )
                )
                continue

            voice_jp = record.voice_jp
            voice_en = translate_va_name(voice_jp, va_map)

            existing_assets = active_by_id.get(tex_id, [])
            if existing_assets and not config.reference_audit:
                decisions.append(
                    TriageDecision(
                        texture_id=tex_id,
                        filename=jp_path.name,
                        jp_path=jp_path,
                        jp_dimensions=jp_dims,
                        jp_palette=jp_pal,
                        jp_sha256=jp_sha,
                        unit_name=record.unit_name,
                        unit_name_jp=record.unit_name_jp,
                        base_character=record.base_character,
                        folder_name=record.folder_name,
                        rarity=record.rarity,
                        target_style=record.target_style,
                        mapping_status=record.mapping_status,
                        profile_status=record.profile_status,
                        bucket=BUCKET_EXISTING,
                        reason=f"Already present in active EN tree ({existing_assets[0].relative_path}).",
                        source_en_path=existing_assets[0].path,
                        source_en_style=existing_assets[0].palette,
                        source_en_voice_jp=voice_jp,
                        voice_jp=voice_jp,
                        voice_en=voice_en,
                        is_collab=record.is_collab,
                        is_duo=record.is_duo,
                        in_excluded_dir=in_excl,
                        name_source=record.name_source,
                        unmapped_tokens=record.unmapped_tokens,
                    )
                )
                continue

            # Guardrail: NEVER silently render raw Japanese text onto an English nameplate
            if record.mapping_status == "UNMAPPED_JP_NAME":
                toks = ", ".join(record.unmapped_tokens) or record.unit_name_jp
                decisions.append(
                    TriageDecision(
                        texture_id=tex_id,
                        filename=jp_path.name,
                        jp_path=jp_path,
                        jp_dimensions=jp_dims,
                        jp_palette=jp_pal,
                        jp_sha256=jp_sha,
                        unit_name="",
                        unit_name_jp=record.unit_name_jp,
                        base_character="",
                        folder_name="Unmapped",
                        rarity=record.rarity,
                        target_style=record.target_style,
                        mapping_status="UNMAPPED_JP_NAME",
                        profile_status=record.profile_status,
                        bucket=BUCKET_SPECIAL_STYLE,
                        reason=(
                            f"Unmapped Japanese character name ({toks}). "
                            "Add mapping to name_overrides.json or 1_Names.txt before rendering."
                        ),
                        voice_jp=voice_jp,
                        voice_en=voice_en,
                        is_collab=record.is_collab,
                        is_duo=record.is_duo,
                        in_excluded_dir=in_excl,
                        name_source="unmapped",
                        unmapped_tokens=record.unmapped_tokens,
                    )
                )
                continue

            if record.mapping_status != "MAPPED" or record.target_style not in (STYLE_PINK, STYLE_GOLDEN):
                decisions.append(
                    TriageDecision(
                        texture_id=tex_id,
                        filename=jp_path.name,
                        jp_path=jp_path,
                        jp_dimensions=jp_dims,
                        jp_palette=jp_pal,
                        jp_sha256=jp_sha,
                        unit_name=record.unit_name,
                        unit_name_jp=record.unit_name_jp,
                        base_character=record.base_character,
                        folder_name=record.folder_name,
                        rarity=record.rarity,
                        target_style=record.target_style,
                        mapping_status=record.mapping_status,
                        profile_status=record.profile_status,
                        bucket=BUCKET_SPECIAL_STYLE,
                        reason=f"Ambiguous metadata or unsupported rarity ({record.mapping_status}, {record.target_style}).",
                        voice_jp=voice_jp,
                        voice_en=voice_en,
                        is_collab=record.is_collab,
                        is_duo=record.is_duo,
                        in_excluded_dir=in_excl,
                        name_source=record.name_source,
                    )
                )
                continue

            if config.options.strict_palette and PIL_AVAILABLE and jp_pal not in (STYLE_UNKNOWN, record.target_style):
                decisions.append(
                    TriageDecision(
                        texture_id=tex_id,
                        filename=jp_path.name,
                        jp_path=jp_path,
                        jp_dimensions=jp_dims,
                        jp_palette=jp_pal,
                        jp_sha256=jp_sha,
                        unit_name=record.unit_name,
                        unit_name_jp=record.unit_name_jp,
                        base_character=record.base_character,
                        folder_name=record.folder_name,
                        rarity=record.rarity,
                        target_style=record.target_style,
                        mapping_status=record.mapping_status,
                        profile_status=record.profile_status,
                        bucket=BUCKET_SPECIAL_STYLE,
                        reason=f"JP palette ({jp_pal}) does not match expected rarity style ({record.target_style}).",
                        voice_jp=voice_jp,
                        voice_en=voice_en,
                        is_collab=record.is_collab,
                        is_duo=record.is_duo,
                        in_excluded_dir=in_excl,
                        name_source=record.name_source,
                    )
                )
                continue

            if config.reference_audit and tex_id in excluded_draft_set:
                decisions.append(TriageDecision(
                    texture_id=tex_id, filename=jp_path.name, jp_path=jp_path,
                    jp_dimensions=jp_dims, jp_palette=jp_pal, jp_sha256=jp_sha,
                    unit_name=record.unit_name, unit_name_jp=record.unit_name_jp,
                    base_character=record.base_character, folder_name=record.folder_name,
                    rarity=record.rarity, target_style=record.target_style,
                    mapping_status=record.mapping_status, profile_status=record.profile_status,
                    bucket=BUCKET_SPECIAL_STYLE, reason="NONE: excluded ID; no automatic candidate.",
                    voice_jp=voice_jp, voice_en=voice_en,
                ))
                continue

            char_templates = templates_by_char.get(record.character_key, {})
            same_style_candidates = filter_voice_compatible_templates(
                char_templates.get(record.target_style, []), voice_jp, db_records
            )
            opposite_style = STYLE_GOLDEN if record.target_style == STYLE_PINK else STYLE_PINK
            opp_style_candidates = filter_voice_compatible_templates(
                char_templates.get(opposite_style, []), voice_jp, db_records
            )

            exact_tpl, exact_dim_mismatch = pick_best_template(same_style_candidates, (jp_w, jp_h), preferred_id=tex_id if use_global_only else None)
            if exact_tpl is not None:
                src_rec = db_records.get(exact_tpl.texture_id)
                src_voice_jp = src_rec.voice_jp if src_rec is not None else ""
                if voices_conflict(src_voice_jp, voice_jp):
                    raise RuntimeError(
                        f"VA-parity guardrail violated on EXACT_MATCH {tex_id}: "
                        f"source {exact_tpl.texture_id} ({src_voice_jp}) != target ({voice_jp})"
                    )
                dest_path = staged_exact_root / record.folder_name / jp_path.name
                guard.assert_run_writable(dest_path)
                applied = False
                if apply_stage:
                    dest_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(exact_tpl.path, dest_path)
                    if sha256_file(dest_path) != exact_tpl.sha256:
                        raise RuntimeError(f"SHA-256 verification failed after copy: {dest_path}")
                    applied = True
                decisions.append(
                    TriageDecision(
                        texture_id=tex_id,
                        filename=jp_path.name,
                        jp_path=jp_path,
                        jp_dimensions=jp_dims,
                        jp_palette=jp_pal,
                        jp_sha256=jp_sha,
                        unit_name=record.unit_name,
                        unit_name_jp=record.unit_name_jp,
                        base_character=record.base_character,
                        folder_name=record.folder_name,
                        rarity=record.rarity,
                        target_style=record.target_style,
                        mapping_status=record.mapping_status,
                        profile_status=record.profile_status,
                        bucket=BUCKET_EXACT_MATCH,
                        reason=f"Exact ({record.base_character}, {record.target_style}, {jp_dims}) match from {exact_tpl.relative_path}.",
                        source_en_path=exact_tpl.path,
                        source_en_style=record.target_style,
                        source_en_voice_jp=src_voice_jp,
                        output_path=dest_path,
                        applied=applied,
                        voice_jp=voice_jp,
                        voice_en=voice_en,
                        is_collab=record.is_collab,
                        is_duo=record.is_duo,
                        in_excluded_dir=in_excl,
                        name_source=record.name_source,
                    )
                )
                continue

            if exact_dim_mismatch is not None:
                src_rec = db_records.get(exact_dim_mismatch.texture_id)
                src_voice_jp = src_rec.voice_jp if src_rec is not None else ""
                offset = (
                    can_pad_canvas((exact_dim_mismatch.width, exact_dim_mismatch.height), (jp_w, jp_h))
                    if config.options.pad_canvas
                    else None
                )
                if offset is not None:
                    if voices_conflict(src_voice_jp, voice_jp):
                        raise RuntimeError(
                            f"VA-parity guardrail violated on padded EXACT_MATCH {tex_id}: "
                            f"source {exact_dim_mismatch.texture_id} ({src_voice_jp}) != target ({voice_jp})"
                        )
                    dest_path = staged_exact_root / record.folder_name / jp_path.name
                    guard.assert_run_writable(dest_path)
                    applied = False
                    if apply_stage:
                        pad_png_canvas(
                            src_path=exact_dim_mismatch.path,
                            dst_path=dest_path,
                            target_size=(jp_w, jp_h),
                            offset=offset,
                        )
                        applied = True
                    decisions.append(
                        TriageDecision(
                            texture_id=tex_id,
                            filename=jp_path.name,
                            jp_path=jp_path,
                            jp_dimensions=jp_dims,
                            jp_palette=jp_pal,
                            jp_sha256=jp_sha,
                            unit_name=record.unit_name,
                            unit_name_jp=record.unit_name_jp,
                            base_character=record.base_character,
                            folder_name=record.folder_name,
                            rarity=record.rarity,
                            target_style=record.target_style,
                            mapping_status=record.mapping_status,
                            profile_status=record.profile_status,
                            bucket=BUCKET_EXACT_MATCH,
                            reason=(
                                f"Padded same-style ({record.base_character}, {record.target_style}, "
                                f"{exact_dim_mismatch.width}x{exact_dim_mismatch.height} -> {jp_dims} "
                                f"at offset {offset[0]},{offset[1]}) from {exact_dim_mismatch.relative_path}."
                            ),
                            source_en_path=exact_dim_mismatch.path,
                            source_en_style=record.target_style,
                            source_en_voice_jp=src_voice_jp,
                            output_path=dest_path,
                            applied=applied,
                            padded=True,
                            padding_offset=f"{offset[0]},{offset[1]}",
                            voice_jp=voice_jp,
                            voice_en=voice_en,
                            is_collab=record.is_collab,
                            is_duo=record.is_duo,
                            in_excluded_dir=in_excl,
                            name_source=record.name_source,
                        )
                    )
                    continue

                decisions.append(
                    TriageDecision(
                        texture_id=tex_id,
                        filename=jp_path.name,
                        jp_path=jp_path,
                        jp_dimensions=jp_dims,
                        jp_palette=jp_pal,
                        jp_sha256=jp_sha,
                        unit_name=record.unit_name,
                        unit_name_jp=record.unit_name_jp,
                        base_character=record.base_character,
                        folder_name=record.folder_name,
                        rarity=record.rarity,
                        target_style=record.target_style,
                        mapping_status=record.mapping_status,
                        profile_status=record.profile_status,
                        bucket=BUCKET_SPECIAL_STYLE,
                        reason=(
                            f"Dimension mismatch: JP is {jp_dims} but EN template "
                            f"({exact_dim_mismatch.relative_path}) is "
                            f"{exact_dim_mismatch.width}x{exact_dim_mismatch.height}."
                        ),
                        source_en_path=exact_dim_mismatch.path,
                        source_en_style=record.target_style,
                        source_en_voice_jp=src_voice_jp,
                        voice_jp=voice_jp,
                        voice_en=voice_en,
                        is_collab=record.is_collab,
                        is_duo=record.is_duo,
                        in_excluded_dir=in_excl,
                        name_source=record.name_source,
                    )
                )
                continue

            opp_tpl, opp_dim_mismatch = pick_best_template(opp_style_candidates, (jp_w, jp_h), preferred_id=tex_id if use_global_only else None)
            if opp_tpl is not None:
                src_rec = db_records.get(opp_tpl.texture_id)
                src_voice_jp = src_rec.voice_jp if src_rec is not None else ""
                if voices_conflict(src_voice_jp, voice_jp):
                    raise RuntimeError(
                        f"VA-parity guardrail violated on NEEDS_RECOLOR {tex_id}: "
                        f"source {opp_tpl.texture_id} ({src_voice_jp}) != target ({voice_jp})"
                    )
                staged_path = recolor_root / record.folder_name / jp_path.name
                guard.assert_run_writable(staged_path)
                did_recolor = False
                if recolor:
                    recolor_png(
                        src_path=opp_tpl.path,
                        dst_path=staged_path,
                        src_style=opposite_style,
                        dst_style=record.target_style,
                        calibration=calibration,
                    )
                    did_recolor = True
                decisions.append(
                    TriageDecision(
                        texture_id=tex_id,
                        filename=jp_path.name,
                        jp_path=jp_path,
                        jp_dimensions=jp_dims,
                        jp_palette=jp_pal,
                        jp_sha256=jp_sha,
                        unit_name=record.unit_name,
                        unit_name_jp=record.unit_name_jp,
                        base_character=record.base_character,
                        folder_name=record.folder_name,
                        rarity=record.rarity,
                        target_style=record.target_style,
                        mapping_status=record.mapping_status,
                        profile_status=record.profile_status,
                        bucket=BUCKET_NEEDS_RECOLOR,
                        reason=(
                            f"Only opposite style ({opposite_style}) exists in EN "
                            f"({opp_tpl.relative_path}); requires {record.target_style} recolor review."
                        ),
                        source_en_path=opp_tpl.path,
                        source_en_style=opposite_style,
                        source_en_voice_jp=src_voice_jp,
                        output_path=staged_path,
                        recolored=did_recolor,
                        voice_jp=voice_jp,
                        voice_en=voice_en,
                        is_collab=record.is_collab,
                        is_duo=record.is_duo,
                        in_excluded_dir=in_excl,
                        name_source=record.name_source,
                    )
                )
                continue

            if opp_dim_mismatch is not None:
                src_rec = db_records.get(opp_dim_mismatch.texture_id)
                src_voice_jp = src_rec.voice_jp if src_rec is not None else ""
                offset = (
                    can_pad_canvas((opp_dim_mismatch.width, opp_dim_mismatch.height), (jp_w, jp_h))
                    if config.options.pad_canvas
                    else None
                )
                if offset is not None:
                    if voices_conflict(src_voice_jp, voice_jp):
                        raise RuntimeError(
                            f"VA-parity guardrail violated on padded NEEDS_RECOLOR {tex_id}: "
                            f"source {opp_dim_mismatch.texture_id} ({src_voice_jp}) != target ({voice_jp})"
                        )
                    staged_path = recolor_root / record.folder_name / jp_path.name
                    guard.assert_run_writable(staged_path)
                    did_recolor = False
                    if recolor:
                        recolor_png(
                            src_path=opp_dim_mismatch.path,
                            dst_path=staged_path,
                            src_style=opposite_style,
                            dst_style=record.target_style,
                            calibration=calibration,
                            pad_target_size=(jp_w, jp_h),
                            pad_offset=offset,
                        )
                        did_recolor = True
                    decisions.append(
                        TriageDecision(
                            texture_id=tex_id,
                            filename=jp_path.name,
                            jp_path=jp_path,
                            jp_dimensions=jp_dims,
                            jp_palette=jp_pal,
                            jp_sha256=jp_sha,
                            unit_name=record.unit_name,
                            unit_name_jp=record.unit_name_jp,
                            base_character=record.base_character,
                            folder_name=record.folder_name,
                            rarity=record.rarity,
                            target_style=record.target_style,
                            mapping_status=record.mapping_status,
                            profile_status=record.profile_status,
                            bucket=BUCKET_NEEDS_RECOLOR,
                            reason=(
                                f"Only opposite style ({opposite_style}) exists in EN "
                                f"({opp_dim_mismatch.relative_path}, "
                                f"{opp_dim_mismatch.width}x{opp_dim_mismatch.height}); "
                                f"recolored to {record.target_style} and padded to {jp_dims} "
                                f"at offset {offset[0]},{offset[1]}."
                            ),
                            source_en_path=opp_dim_mismatch.path,
                            source_en_style=opposite_style,
                            source_en_voice_jp=src_voice_jp,
                            output_path=staged_path,
                            recolored=did_recolor,
                            padded=True,
                            padding_offset=f"{offset[0]},{offset[1]}",
                            voice_jp=voice_jp,
                            voice_en=voice_en,
                            is_collab=record.is_collab,
                            is_duo=record.is_duo,
                            in_excluded_dir=in_excl,
                            name_source=record.name_source,
                        )
                    )
                    continue

                decisions.append(
                    TriageDecision(
                        texture_id=tex_id,
                        filename=jp_path.name,
                        jp_path=jp_path,
                        jp_dimensions=jp_dims,
                        jp_palette=jp_pal,
                        jp_sha256=jp_sha,
                        unit_name=record.unit_name,
                        unit_name_jp=record.unit_name_jp,
                        base_character=record.base_character,
                        folder_name=record.folder_name,
                        rarity=record.rarity,
                        target_style=record.target_style,
                        mapping_status=record.mapping_status,
                        profile_status=record.profile_status,
                        bucket=BUCKET_SPECIAL_STYLE,
                        reason=(
                            f"Dimension mismatch on opposite-style template: JP is {jp_dims} "
                            f"but EN ({opp_dim_mismatch.relative_path}) is "
                            f"{opp_dim_mismatch.width}x{opp_dim_mismatch.height}."
                        ),
                        source_en_path=opp_dim_mismatch.path,
                        source_en_style=opposite_style,
                        source_en_voice_jp=src_voice_jp,
                        voice_jp=voice_jp,
                        voice_en=voice_en,
                        is_collab=record.is_collab,
                        is_duo=record.is_duo,
                        in_excluded_dir=in_excl,
                        name_source=record.name_source,
                    )
                )
                continue

            # Neither PINK nor GOLDEN exists for this character in EN.
            missing_dest = missing_masters_root / record.folder_name / jp_path.name
            guard.assert_run_writable(missing_dest)
            missing_dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(jp_path, missing_dest)

            draft_path = draft_root / record.folder_name / jp_path.name
            guard.assert_run_writable(draft_path)
            did_draft = False
            draft_excluded = tex_id in excluded_draft_set
            display_name = format_draft_display_name(record)
            if (
                effective_render_drafts
                and resolved_font is not None
                and not draft_excluded
                and not contains_japanese_script(display_name)
            ):
                render_draft_png(
                    text=display_name,
                    width=jp_w,
                    height=jp_h,
                    style=record.target_style,
                    font_path=resolved_font,
                    dst_path=draft_path,
                    va_text=voice_en,
                )
                did_draft = True

            reason = "No EN template exists for this character in either style."
            if draft_excluded:
                reason += f" Draft rendering excluded by ID policy ({tex_id})."
            elif did_draft:
                reason += " Two-line draft rendered into reports/Draft_Rendered/."

            decisions.append(
                TriageDecision(
                    texture_id=tex_id,
                    filename=jp_path.name,
                    jp_path=jp_path,
                    jp_dimensions=jp_dims,
                    jp_palette=jp_pal,
                    jp_sha256=jp_sha,
                    unit_name=record.unit_name,
                    unit_name_jp=record.unit_name_jp,
                    base_character=record.base_character,
                    folder_name=record.folder_name,
                    rarity=record.rarity,
                    target_style=record.target_style,
                    mapping_status=record.mapping_status,
                    profile_status=record.profile_status,
                    bucket=BUCKET_MISSING_MASTER,
                    reason=reason,
                    output_path=draft_path if did_draft else None,
                    draft_rendered=did_draft,
                    voice_jp=voice_jp,
                    voice_en=voice_en,
                    missing_master_path=missing_dest,
                    is_collab=record.is_collab,
                    is_duo=record.is_duo,
                    in_excluded_dir=in_excl,
                    name_source=record.name_source,
                )
            )

        for decision in decisions:
            installed = active_by_id.get(decision.texture_id, [])
            decision.active_en_path = installed[0].path if installed else None
            decision.reference_origin = (
                "ACTIVE_EN" if decision.bucket == BUCKET_EXISTING
                else reference_origin
            )
            if decision.bucket == BUCKET_SPECIAL_STYLE:
                decision.reason = "NONE — no automatic generation. " + decision.reason
            if decision.bucket != BUCKET_EXISTING:
                decision.reason += f" Reference source: {reference_origin}. Active EN: " + (
                    str(decision.active_en_path) if decision.active_en_path else "not installed"
                )
        # Post-run protected folder verification
        violations = guard.verify_snapshots_unchanged(pre_snapshots, allow_global_additions=False)
        if violations:
            raise ProtectedPathError("Protected folders were modified during run(): " + "; ".join(violations))

        reports = _write_reports(
            decisions=decisions,
            work_dir=work_dir,
            profile_mismatches=profile_mismatches,
            calibration=calibration,
            schema_info=schema_info,
            apply_stage=apply_stage,
            jp_hash_groups=jp_hash_groups,
            excluded_draft_ids=excluded_draft_set,
            embed_images=effective_embed,
            draft_font_used=resolved_font,
        )
        unmapped_count = sum(1 for d in decisions if d.mapping_status == "UNMAPPED_JP_NAME")
        cal_summary = (
            f"2D LUT {calibration.v_bins}x{calibration.s_bins}: "
            f"{calibration.aligned_pair_count}/{calibration.pair_count} aligned Global pairs"
        )
        return RunResult(
            module_id=self.module_id,
            decisions=decisions,
            reports=reports,
            schema_kind=schema_info.schema_kind,
            unmapped_count=unmapped_count,
            calibration_summary=cal_summary,
        )

    def promote(
        self,
        config: QuriaConfig,
        *,
        apply_changes: bool = False,
        fan_out: bool = True,
        move_files: bool = False,
        from_exact_dir: Optional[Path] = None,
        from_recolor_dir: Optional[Path] = None,
        from_refit_dir: Optional[Path] = None,
        from_draft_dir: Optional[Path] = None,
        allow_network: bool = True,
    ) -> PromoteResult:
        """Promote staged PNGs into pure provenance folders with strict guards.

        Routing:
          - Staged_Exact_Match/     -> Global/<Character>/   (STRICT ADD-ONLY)
          - Needs_Review_Recolored/ -> Re_Color/<Character>/ (+ alt fan-out to Re_Color/)
          - reports/Draft_Rendered/ -> Re_Image/<Character>/ (+ alt fan-out to Re_Image/)
          - Manual/                 -> STRICTLY READ-ONLY across all operations.
        """
        del from_refit_dir  # Name module does not use Re_Fit/.
        en_dir = config.active_en_path_for("name")
        if en_dir is None or not en_dir.is_dir():
            raise FileNotFoundError(f"Active EN directory not found: {en_dir}")

        out_cfg = config.outputs
        ensure_safe_subdirs(
            en_dir,
            (out_cfg.global_subdir, out_cfg.manual_subdir, out_cfg.recolor_subdir, out_cfg.reimage_subdir),
        )
        guard = ProtectedFolderGuard(
            en_dir,
            global_subdir=out_cfg.global_subdir,
            manual_subdir=out_cfg.manual_subdir,
        )
        pre_snapshots = guard.capture_protected_snapshots()

        resolved = self._resolve_inputs(config, allow_network=allow_network)
        master_db = resolved["master_db"]
        jp_dir = resolved["jp_dir"]
        assert master_db is not None

        work_dir = config.work_path_for("name")
        exact_src = from_exact_dir or (work_dir / "Staged_Exact_Match")
        recolor_src = from_recolor_dir or (work_dir / "Needs_Review_Recolored")
        draft_src = from_draft_dir or (work_dir / "reports" / "Draft_Rendered")

        global_root = en_dir / out_cfg.global_subdir
        recolor_root = en_dir / out_cfg.recolor_subdir
        reimage_root = en_dir / out_cfg.reimage_subdir

        active_by_id, _, preferred_folder_map, collab_texture_ids = scan_en_name_tree(
            en_root=en_dir,
            global_subdir=out_cfg.global_subdir,
            manual_subdir=out_cfg.manual_subdir,
            recolor_subdir=out_cfg.recolor_subdir,
            reimage_subdir=out_cfg.reimage_subdir,
            excluded_release_dirs=config.options.excluded_release_dirs,
            include_excluded=config.options.include_excluded_dirs,
        )
        name_resolver = NameResolver(
            overrides_path=config.name_overrides_path,
            names_dict_path=resolved["name_dict"],
            unit_names_path=resolved["unit_names"],
        )
        identity_fn = make_identity_resolver(name_resolver)
        known_collab_names = detect_known_collab_names(master_db, collab_texture_ids, name_resolver)
        db_records, _, _ = load_master_db(
            db_path=master_db,
            resolver=name_resolver,
            known_collab_names=known_collab_names,
            preferred_folder_map=preferred_folder_map,
            identity_fn=identity_fn,
        )

        jp_dims_by_id: dict[int, tuple[int, int]] = {}
        if jp_dir is not None and jp_dir.is_dir():
            for tid, jp_path in require_name_textures(jp_dir).items():
                jp_dims_by_id[tid] = read_png_dimensions(jp_path)

        result = PromoteResult()
        claimed_ids = set(active_by_id.keys())
        fan_out_masters: list[tuple[UnitRecord, Path, tuple[int, int], Path, bool]] = []

        stages = [
            (exact_src, global_root, True, result.promoted_global),
            (recolor_src, recolor_root, False, result.promoted_recolor),
            (draft_src, reimage_root, False, result.promoted_reimage),
        ]

        external = config.resolve_path(config.sources.global_datamine_root)
        for src_dir, dest_root, is_global_add_only, bucket_list in stages:
            src_resolved = src_dir.resolve()
            if external is not None and (
                external == src_resolved or external in src_resolved.parents or src_resolved in external.parents
            ):
                raise ProtectedPathError("Original Global assets must not be used as promotion staging.")
            if not src_dir.exists():
                continue
            for png_path in sorted(src_dir.rglob("*.png")):
                tex_id = parse_texture_id(png_path.name)
                if tex_id is None:
                    continue
                record = db_records.get(tex_id)
                if record is None or record.mapping_status != "MAPPED":
                    result.skipped.append((png_path, "Unmapped or missing DB metadata"))
                    continue
                if tex_id in claimed_ids:
                    result.skipped.append((png_path, "Texture ID already exists in active EN tree"))
                    continue

                dest_path = dest_root / record.folder_name / png_path.name
                if dest_path.exists():
                    result.skipped.append((png_path, f"Destination already exists: {dest_path}"))
                    continue

                guard.assert_promote_writable(dest_path, allow_global_add_only=is_global_add_only)
                dims = read_png_dimensions(png_path)
                if apply_changes:
                    dest_path.parent.mkdir(parents=True, exist_ok=True)
                    if move_files:
                        shutil.move(str(png_path), str(dest_path))
                    else:
                        shutil.copy2(png_path, dest_path)

                claimed_ids.add(tex_id)
                bucket_list.append((png_path, dest_path))
                fan_out_masters.append(
                    (record, dest_path if apply_changes else png_path, dims, dest_root, is_global_add_only)
                )

        # Audit classifies every ID; never fan out to unreviewed or NONE IDs.
        if fan_out and jp_dims_by_id and not config.reference_audit:
            for master_rec, master_path, master_dims, dest_root, is_global_add_only in fan_out_masters:
                for alt_id, alt_dims in sorted(jp_dims_by_id.items()):
                    if alt_id in claimed_ids:
                        continue
                    alt_rec = db_records.get(alt_id)
                    if alt_rec is None or alt_rec.mapping_status != "MAPPED":
                        continue
                    if voices_conflict(master_rec.voice_jp, alt_rec.voice_jp):
                        continue
                    if (
                        alt_rec.character_key == master_rec.character_key
                        and alt_rec.target_style == master_rec.target_style
                        and alt_dims == master_dims
                    ):
                        alt_dest = dest_root / alt_rec.folder_name / f"chara_name_{alt_id}.png"
                        if alt_dest.exists():
                            continue
                        guard.assert_promote_writable(alt_dest, allow_global_add_only=is_global_add_only)
                        if apply_changes:
                            alt_dest.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(master_path, alt_dest)
                        claimed_ids.add(alt_id)
                        result.fanned_out.append((master_path, alt_dest))

        violations = guard.verify_snapshots_unchanged(pre_snapshots, allow_global_additions=apply_changes)
        if violations:
            raise ProtectedPathError("Protected folder violation during promote(): " + "; ".join(violations))

        return result

    def approve_single(
        self,
        config: QuriaConfig,
        decision: TriageDecision,
        *,
        move_file: bool = False,
    ) -> Path:
        """Promote a single reviewed staged asset directly from GUI preview pane."""
        assert_reference_isolated(config)
        en_dir = config.active_en_path_for("name")
        if en_dir is None or not en_dir.is_dir():
            raise FileNotFoundError(f"Active EN directory not found: {en_dir}")
        # Match scan_en_name_tree()/promote(): excluded release folders do not
        # claim an active ID unless include_excluded_dirs is explicitly enabled.
        excluded_lower = {d.casefold() for d in config.options.excluded_release_dirs}
        if any(
            p.is_file()
            and parse_texture_id(p.name) == decision.texture_id
            and (
                config.options.include_excluded_dirs
                or not any(part.casefold() in excluded_lower for part in p.relative_to(en_dir).parts[:-1])
            )
            for p in en_dir.rglob("*.png")
        ):
            raise ProtectedPathError(f"ID {decision.texture_id} already exists in EN tree; replacement requires a separate reviewed migration.")
        if decision.output_path is None or not decision.output_path.is_file():
            raise FileNotFoundError(f"No staged output file exists for ID {decision.texture_id}.")

        if config.work_path_for("name").resolve() not in decision.output_path.resolve().parents:
            raise ProtectedPathError("Only generated staging files can be promoted.")
        out_cfg = config.outputs
        guard = ProtectedFolderGuard(
            en_dir, global_subdir=out_cfg.global_subdir, manual_subdir=out_cfg.manual_subdir
        )

        if decision.bucket == BUCKET_EXACT_MATCH:
            dest_root = en_dir / out_cfg.global_subdir
            allow_global = True
        elif decision.bucket == BUCKET_NEEDS_RECOLOR:
            dest_root = en_dir / out_cfg.recolor_subdir
            allow_global = False
        elif decision.bucket == BUCKET_MISSING_MASTER and decision.draft_rendered:
            dest_root = en_dir / out_cfg.reimage_subdir
            allow_global = False
        else:
            raise ValueError(f"Cannot auto-approve item in bucket {decision.bucket!r}.")

        dest_path = dest_root / decision.folder_name / decision.filename
        guard.assert_promote_writable(dest_path, allow_global_add_only=allow_global)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        if move_file:
            shutil.move(str(decision.output_path), str(dest_path))
        else:
            shutil.copy2(decision.output_path, dest_path)
        return dest_path

    def reject_staged(self, config: QuriaConfig, staged_path: Path) -> None:
        """Remove a staged file from work_dir after rejecting it in review (protected folders blocked)."""
        assert_reference_isolated(config)
        en_dir = config.active_en_path_for("name")
        if en_dir is not None:
            guard = ProtectedFolderGuard(
                en_dir,
                global_subdir=config.outputs.global_subdir,
                manual_subdir=config.outputs.manual_subdir,
            )
            guard.assert_deletable(staged_path)
        resolved = staged_path.resolve()
        work_root = config.work_path_for("name").resolve()
        if work_root not in resolved.parents:
            raise ProtectedPathError(f"Refusing to delete file outside work_dir: {resolved}")
        if resolved.is_file():
            resolved.unlink()

    def build_previews(
        self,
        config: QuriaConfig,
        *,
        embed_images: Optional[bool] = None,
        output_html: Optional[Path] = None,
        allow_network: bool = True,
    ) -> dict[str, Any]:
        resolved = self._resolve_inputs(config, allow_network=allow_network)
        jp_dir = resolved["jp_dir"]
        assert jp_dir is not None
        effective_embed = (
            config.options.embed_gallery_images if embed_images is None else bool(embed_images)
        )
        return build_previews_from_manifest(
            work_dir=config.work_path_for("name"),
            jp_dir=jp_dir,
            embed_images=effective_embed,
            output_html=output_html,
            module_label="Name",
        )

    def validate(
        self,
        config: QuriaConfig,
        *,
        check_git_clean: bool = True,
        allow_network: bool = True,
    ) -> ValidationSummary:
        en_dir = config.active_en_path_for("name")
        if en_dir is None or not en_dir.is_dir():
            raise FileNotFoundError(f"Active EN directory not found: {en_dir}")
        resolved = self._resolve_inputs(config, allow_network=allow_network)
        jp_dir = resolved["jp_dir"]
        assert jp_dir is not None
        return validate_name_run(
            active_en_dir=en_dir,
            work_dir=config.work_path_for("name"),
            jp_dir=jp_dir,
            global_subdir=config.outputs.global_subdir,
            manual_subdir=config.outputs.manual_subdir,
            excluded_release_dirs=config.options.excluded_release_dirs,
            excluded_draft_ids=config.options.excluded_draft_ids,
            check_git_clean=check_git_clean,
        )
