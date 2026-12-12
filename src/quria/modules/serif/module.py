"""SerifTextureModule: Active chara_serif_<unit_id>[_<nn>].png localization pipeline.

Staging & Provenance Contract:
  - Automated `run`:
      * NEVER mutates `Global/`, legacy `Crunchyroll/`, `Manual/`, `Re_Color/`, or `Re_Image/`.
      * Copies missing/unmapped JP references into `work_dir/reports/Missing_Masters/<Character>/`.
      * Renders Crunchyroll-calibrated EN Serif drafts into `work_dir/reports/Draft_Rendered/<Character>/`
        ONLY for verified English serif lines (strictly excluding `UNMAPPED_TEXT` / raw JP).
      * Zero cross-alt or cross-variant cloning: every `(unit_id, variant)` is triaged independently.
  - Explicit `promote`:
      * `reports/Draft_Rendered/` -> `Re_Image/<Character>/` (zero fan-out)
      * `Staged_Exact_Match/`     -> `Global/<Character>/` (strict add-only, if present)
      * `Needs_Review_Recolored/` -> `Re_Color/<Character>/` (if present)
      * `Manual/` & `Crunchyroll/` -> STRICTLY READ-ONLY across all operations.
"""

from __future__ import annotations

import csv
import shutil
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from quria import APP_BRANDING
from quria.core.config import (
    PreflightItem,
    PreflightReport,
    QuriaConfig,
    check_jp_texture_matches,
    discover_jp_textures,
    run_preflight,
)
from quria.core.database import (
    DatabaseSchemaInfo,
    STYLE_PINK,
    STYLE_UNKNOWN,
    detect_db_schema,
    load_master_db,
    open_sqlite_readonly,
)
from quria.core.fetcher import AssetFetcher
from quria.core.gallery import build_previews_from_manifest, render_gallery_html
from quria.core.guards import ProtectedFolderGuard, ProtectedPathError, ensure_safe_subdirs, sha256_file
from quria.core.name_resolver import NameResolver, load_va_translation_map, translate_va_name
from quria.core.plugin import (
    BUCKET_EXACT_MATCH,
    BUCKET_EXISTING,
    BUCKET_MISSING_MASTER,
    BUCKET_NEEDS_RECOLOR,
    BUCKET_SPECIAL_STYLE,
    BUCKET_UNMAPPED_TEXT,
    PromoteResult,
    RunResult,
    TextureModule,
    TriageDecision,
)
from quria.core.recolor import PIL_AVAILABLE, read_png_dimensions
from quria.core.validator import ValidationSummary, validate_serif_run
from quria.modules.name.identity import make_identity_resolver
from quria.modules.serif.assets import (
    CHARA_SERIF_RE,
    format_variant_key,
    parse_serif_filename,
    scan_en_serif_tree,
    variant_display_label,
)
from quria.modules.serif.layout import render_serif_png, resolve_serif_font
from quria.modules.serif.text_resolver import SerifTextResolver


def _clean_directory(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)


def _resolve_character_text_dir(config: QuriaConfig, name_dict_path: Optional[Path]) -> Optional[Path]:
    """Resolve explicit `character_text_dir` or fall back to sibling `Text/Character/` of `1_Names.txt`."""
    explicit = config.sources.character_text_dir.resolved_local_path(config.base_dir)
    if explicit is not None and explicit.is_dir():
        return explicit
    if name_dict_path is not None and name_dict_path.is_file():
        parent = name_dict_path.parent
        if parent.is_dir() and any(
            p.suffix.lower() == ".txt" and not p.name.startswith(("1_", "2_", "3_", "4_", "5_", "6_", "_"))
            for p in parent.iterdir()
        ):
            return parent
    return None


def _write_serif_reports(
    decisions: list[TriageDecision],
    work_dir: Path,
    schema_info: DatabaseSchemaInfo,
    embed_images: bool,
    serif_font_used: Optional[Path] = None,
) -> dict[str, Path]:
    """Write Serif manifest.csv, missing_masters.csv, unmapped_serifs.csv, special_style_review.csv, report MD, gallery.html."""
    reports_dir = work_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    manifest_path = reports_dir / "manifest.csv"
    missing_path = reports_dir / "missing_masters.csv"
    unmapped_path = reports_dir / "unmapped_serifs.csv"
    special_path = reports_dir / "special_style_review.csv"
    coverage_path = reports_dir / "serif_coverage_report.md"
    gallery_path = reports_dir / "gallery.html"

    manifest_fields = [
        "texture_id",
        "unit_id",
        "variant",
        "variant_label",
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
        "jp_path",
        "mapping_status",
        "text_source",
        "source_text_jp",
        "target_text_en",
        "profile_status",
        "source_en_path",
        "output_path",
        "draft_rendered",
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
            writer.writerow(
                {
                    "texture_id": dec.texture_id,
                    "unit_id": "" if dec.unit_id is None else dec.unit_id,
                    "variant": dec.variant,
                    "variant_label": dec.variant_label,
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
                    "jp_path": str(dec.jp_path),
                    "mapping_status": dec.mapping_status,
                    "text_source": dec.text_source,
                    "source_text_jp": dec.source_text_jp,
                    "target_text_en": dec.target_text_en,
                    "profile_status": dec.profile_status,
                    "source_en_path": str(dec.source_en_path) if dec.source_en_path else "",
                    "output_path": str(dec.output_path) if dec.output_path else "",
                    "draft_rendered": dec.draft_rendered,
                    "voice_jp": dec.voice_jp,
                    "voice_en": dec.voice_en,
                    "missing_master_path": str(dec.missing_master_path) if dec.missing_master_path else "",
                    "in_excluded_dir": dec.in_excluded_dir,
                    "reason": dec.reason,
                }
            )

    # missing_masters.csv (mapped EN text ready/rendered as drafts)
    missing_items = [d for d in decisions if d.bucket == BUCKET_MISSING_MASTER]
    with missing_path.open("w", newline="", encoding="utf-8-sig") as stream:
        fields = [
            "filename",
            "unit_id",
            "variant",
            "variant_label",
            "character",
            "folder_name",
            "jp_dimensions",
            "text_source",
            "jp_text",
            "en_text",
            "draft_rendered",
            "output_path",
        ]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for dec in missing_items:
            writer.writerow(
                {
                    "filename": dec.filename,
                    "unit_id": "" if dec.unit_id is None else dec.unit_id,
                    "variant": dec.variant,
                    "variant_label": dec.variant_label,
                    "character": dec.unit_name or dec.base_character,
                    "folder_name": dec.folder_name,
                    "jp_dimensions": dec.jp_dimensions,
                    "text_source": dec.text_source,
                    "jp_text": dec.source_text_jp,
                    "en_text": dec.target_text_en,
                    "draft_rendered": dec.draft_rendered,
                    "output_path": str(dec.output_path) if dec.output_path else "",
                }
            )

    # unmapped_serifs.csv — directly round-trip re-importable as `serif_dictionary`
    unmapped_items = [d for d in decisions if d.bucket == BUCKET_UNMAPPED_TEXT]
    with unmapped_path.open("w", newline="", encoding="utf-8-sig") as stream:
        fields = [
            "filename",
            "unit_id",
            "variant",
            "variant_label",
            "character",
            "character_jp",
            "jp_dimensions",
            "jp_text",
            "en_text",
        ]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for dec in unmapped_items:
            writer.writerow(
                {
                    "filename": dec.filename,
                    "unit_id": "" if dec.unit_id is None else dec.unit_id,
                    "variant": dec.variant,
                    "variant_label": dec.variant_label,
                    "character": dec.unit_name or dec.base_character,
                    "character_jp": dec.unit_name_jp,
                    "jp_dimensions": dec.jp_dimensions,
                    "jp_text": dec.source_text_jp,
                    "en_text": "",
                }
            )

    # special_style_review.csv
    special_items = [d for d in decisions if d.bucket == BUCKET_SPECIAL_STYLE]
    with special_path.open("w", newline="", encoding="utf-8-sig") as stream:
        fields = [
            "filename",
            "unit_id",
            "variant",
            "unit_name",
            "unit_name_jp",
            "mapping_status",
            "jp_dimensions",
            "reason",
        ]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for dec in special_items:
            writer.writerow(
                {
                    "filename": dec.filename,
                    "unit_id": "" if dec.unit_id is None else dec.unit_id,
                    "variant": dec.variant,
                    "unit_name": dec.unit_name,
                    "unit_name_jp": dec.unit_name_jp,
                    "mapping_status": dec.mapping_status,
                    "jp_dimensions": dec.jp_dimensions,
                    "reason": dec.reason,
                }
            )

    # serif_coverage_report.md
    counts = Counter(d.bucket for d in decisions)
    variant_counts = Counter(d.variant for d in decisions)
    draft_count = sum(1 for d in decisions if d.draft_rendered)
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    lines = [
        f"# {APP_BRANDING} — Serif Coverage Report",
        "",
        f"- Generated: `{timestamp}`",
        f"- Detected DB Schema: `{schema_info.schema_kind}`",
        f"- Pillow available: `{PIL_AVAILABLE}`",
        f"- Total JP datamined Serif textures scanned: **{len(decisions)}**",
        (
            f"- Serif draft renderer: **{draft_count}** rendered into `reports/Draft_Rendered/` "
            f"(font: `{serif_font_used.name if serif_font_used else 'none'}`)"
        ),
        f"- Unmapped Serif text guardrail hits: **{len(unmapped_items)}** (fill `unmapped_serifs.csv` or `serif_overrides.json`)",
        "",
        "## Triage Summary",
        "",
        "| Bucket | Count | Action / Destination |",
        "|---|---:|---|",
        f"| `{BUCKET_EXISTING}` | {counts[BUCKET_EXISTING]} | Preserved untouched in active EN Serif tree (`Global/`/`Crunchyroll/`/`Manual/`/`Re_Image/`/root) |",
        f"| `{BUCKET_MISSING_MASTER}` | {counts[BUCKET_MISSING_MASTER]} | Verified EN serif mapped ({draft_count} rendered in `reports/Draft_Rendered/`) -> promote to `Re_Image/` (zero fan-out) |",
        f"| `{BUCKET_UNMAPPED_TEXT}` | {counts[BUCKET_UNMAPPED_TEXT]} | Guardrail blocked (never renders raw JP or `catch_copy`); JP ref in `reports/Missing_Masters/` & template in `unmapped_serifs.csv` |",
        f"| `{BUCKET_SPECIAL_STYLE}` | {counts[BUCKET_SPECIAL_STYLE]} | Logged in `special_style_review.csv` |",
        "",
        "## Variant Breakdown",
        "",
        "| Variant | Role | Count |",
        "|---|---|---:|",
    ]
    for var_key in sorted(variant_counts, key=lambda v: (0 if v == "base" else 1, v)):
        lines.append(f"| `{var_key}` | {variant_display_label(var_key)} | {variant_counts[var_key]} |")
    coverage_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Portable gallery.html
    gallery_items = [
        {
            "texture_id": d.texture_id,
            "unit_id": d.unit_id if d.unit_id is not None else d.texture_id,
            "variant": d.variant,
            "variant_label": d.variant_label,
            "filename": d.filename,
            "bucket": d.bucket,
            "unit_name": d.unit_name,
            "unit_name_jp": d.unit_name_jp,
            "folder_name": d.folder_name,
            "target_style": d.target_style,
            "jp_dimensions": d.jp_dimensions,
            "voice_en": d.voice_en,
            "mapping_status": d.mapping_status,
            "source_text_jp": d.source_text_jp,
            "target_text_en": d.target_text_en,
            "padded": False,
            "padding_offset": "",
            "draft_rendered": d.draft_rendered,
            "reason": d.reason,
            "jp_path": str(d.jp_path),
            "output_path": str(d.output_path) if d.output_path else "",
            "source_en_path": str(d.source_en_path) if d.source_en_path else "",
        }
        for d in decisions
    ]
    render_gallery_html(
        items=gallery_items,
        gallery_path=gallery_path,
        embed_images=embed_images,
        module_label="Serif",
        schema_label=schema_info.schema_kind,
    )

    return {
        "manifest": manifest_path,
        "missing_masters": missing_path,
        "unmapped_serifs": unmapped_path,
        "special_review": special_path,
        "coverage_report": coverage_path,
        "gallery": gallery_path,
    }


class SerifTextureModule(TextureModule):
    """Active Serif (`chara_serif_<unit_id>[_<nn>].png`) localization module."""

    module_id = "serif"
    display_name = "Serif (Catchphrase & Ascension Banners)"
    description = (
        "Localizes chara_serif_<unit_id>[_<nn>].png gacha/ascension serif banners with "
        "strict per-(unit_id, variant) triage, empirical Bold Serif coral-pink rendering, "
        "and UNMAPPED_TEXT guardrails."
    )
    is_implemented = True
    status_label = "ACTIVE"
    filename_pattern = r"^chara_serif_(\d+)(?:_(\d+))?\.png$"

    @staticmethod
    def parse_serif_filename(filename: str) -> Optional[tuple[int, Optional[int]]]:
        """Parse (unit_id, variant_index) from chara_serif_<unit_id>[_<nn>].png."""
        return parse_serif_filename(filename)

    def preflight(self, config: QuriaConfig) -> PreflightReport:
        base_report = run_preflight(config, module_id="serif")
        items = list(base_report.items)

        # Recursive JP Serif texture count check
        local_jp = config.sources.jp_textures.resolved_local_path(config.base_dir)
        match_item = check_jp_texture_matches(local_jp, CHARA_SERIF_RE, "Serif")
        if match_item is not None:
            items.append(match_item)

        # Warn if active_en_dir points directly inside legacy Crunchyroll/ instead of Alpha/Serif/
        en_dir = config.active_en_path_for("serif")
        if en_dir is not None and en_dir.is_dir() and en_dir.name.casefold() == "crunchyroll":
            items.append(
                PreflightItem(
                    "serif_en_dir_hint",
                    "Active EN Serif Root Hint",
                    "WARNING",
                    (
                        f"Active EN dir points inside legacy '{en_dir.name}/'. "
                        f"Point outputs.serif_active_en_dir to '{en_dir.parent}' to include root manual PNGs "
                        "and keep Crunchyroll/ protected as a read-only Global fallback."
                    ),
                    str(en_dir),
                    required=False,
                )
            )

        # Serif overrides JSON status
        serif_ovr = config.serif_overrides_path
        if serif_ovr is not None and serif_ovr.is_file():
            items.append(
                PreflightItem("serif_overrides", "Serif Overrides JSON", "OK", f"Loaded ({serif_ovr})", str(serif_ovr), required=False)
            )
        else:
            items.append(
                PreflightItem(
                    "serif_overrides",
                    "Serif Overrides JSON",
                    "WARNING",
                    f"Not created yet ({serif_ovr or 'serif_overrides.json'}); will be created when adding overrides.",
                    str(serif_ovr or ""),
                    required=False,
                )
            )

        # Optional Serif dictionary
        sdict_local = config.sources.serif_dictionary.resolved_local_path(config.base_dir)
        if sdict_local is not None:
            if sdict_local.is_file():
                items.append(
                    PreflightItem("serif_dictionary", "Serif Dictionary", "OK", f"Loaded ({sdict_local.name})", str(sdict_local), required=False)
                )
            else:
                items.append(
                    PreflightItem("serif_dictionary", "Serif Dictionary", "WARNING", f"File not found: {sdict_local}", str(sdict_local), required=False)
                )

        # Optional Text/Character/ directory
        name_dict_local = config.sources.name_dictionary.resolved_local_path(config.base_dir)
        char_dir = _resolve_character_text_dir(config, name_dict_local)
        if char_dir is not None:
            items.append(
                PreflightItem("character_text_dir", "Character Text Dir", "OK", f"Ready ({char_dir})", str(char_dir), required=False)
            )

        # Probe unit_profile.catch_copy availability if local master.db exists
        local_db = config.sources.master_db.resolved_local_path(config.base_dir)
        if local_db is not None and local_db.is_file():
            try:
                conn = open_sqlite_readonly(local_db)
                try:
                    schema = detect_db_schema(conn)
                    items.append(
                        PreflightItem(
                            "serif_catch_copy",
                            "DB unit_profile.catch_copy",
                            "OK" if schema.has_catch_copy else "WARNING",
                            f"Column present ({schema.schema_kind})"
                            if schema.has_catch_copy
                            else "catch_copy column not present in unit_profile",
                            str(local_db),
                            required=False,
                        )
                    )
                finally:
                    conn.close()
            except Exception as err:
                items.append(
                    PreflightItem(
                        "serif_catch_copy",
                        "DB unit_profile.catch_copy",
                        "WARNING",
                        f"Could not inspect master.db: {err}",
                        str(local_db),
                        required=False,
                    )
                )

        items.append(
            PreflightItem(
                "serif_module_status",
                "Serif Module Status",
                "OK",
                "Active Serif localization pipeline ready.",
                "",
                required=False,
            )
        )
        return PreflightReport(items=tuple(items))

    def _resolve_inputs(
        self,
        config: QuriaConfig,
        allow_network: bool = True,
    ) -> dict[str, Optional[Path]]:
        work_dir = config.work_path_for("serif")
        fetcher = AssetFetcher(cache_dir=work_dir / "cache")
        base_dir = config.base_dir

        db_res = fetcher.resolve_file(
            config.sources.master_db, base_dir, "master.db", required=True, allow_network=allow_network
        )
        jp_res = fetcher.resolve_directory(
            config.sources.jp_textures, base_dir, "jp_serif_textures", required=True, allow_network=allow_network
        )
        names_res = fetcher.resolve_file(
            config.sources.name_dictionary, base_dir, "1_Names.txt", required=False, allow_network=allow_network
        )
        va_res = fetcher.resolve_file(
            config.sources.va_dictionary, base_dir, "2_Voice Actress.txt", required=False, allow_network=allow_network
        )
        unit_fb_res = fetcher.resolve_file(
            config.sources.unit_names_fallback, base_dir, "unit_names.txt", required=False, allow_network=allow_network
        )
        serif_dict_res = fetcher.resolve_file(
            config.sources.serif_dictionary, base_dir, "serif_dictionary.csv", required=False, allow_network=allow_network
        )
        assert db_res is not None and jp_res is not None
        name_dict_path = names_res.path if names_res else None
        return {
            "master_db": db_res.path,
            "jp_dir": jp_res.path,
            "name_dict": name_dict_path,
            "va_dict": va_res.path if va_res else None,
            "unit_names": unit_fb_res.path if unit_fb_res else None,
            "serif_dict": serif_dict_res.path if serif_dict_res else None,
            "char_text_dir": _resolve_character_text_dir(config, name_dict_path),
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
        del apply_stage, recolor  # Serif uses zero cross-alt cloning and zero recoloring
        en_dir = config.active_en_path_for("serif")
        if en_dir is None or not en_dir.is_dir():
            raise FileNotFoundError(
                f"Active EN Serif directory not configured or moved/missing: {en_dir}. "
                "Update outputs.serif_active_en_dir (or outputs.active_en_dir) in config.json."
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
            readonly_fallback_subdirs=("Crunchyroll",),
        )
        pre_snapshots = guard.capture_protected_snapshots()

        resolved = self._resolve_inputs(config, allow_network=allow_network)
        master_db = resolved["master_db"]
        jp_dir = resolved["jp_dir"]
        assert master_db is not None and jp_dir is not None

        work_dir = config.work_path_for("serif")
        reports_dir = work_dir / "reports"
        missing_masters_root = reports_dir / "Missing_Masters"
        draft_root = reports_dir / "Draft_Rendered"

        effective_render_drafts = True if render_drafts is None else bool(render_drafts)
        effective_embed = (
            config.options.embed_gallery_images if embed_images is None else bool(embed_images)
        )

        resolved_font: Optional[Path] = None
        if effective_render_drafts:
            if not PIL_AVAILABLE:
                raise RuntimeError("--render-drafts requires Pillow. Install with: pip install Pillow")
            resolved_font = resolve_serif_font(config.font_file_path)
            if resolved_font is None:
                raise FileNotFoundError(
                    "Could not locate Georgia Bold, DejaVuSerif-Bold, LiberationSerif-Bold, or fallback Bold font. "
                    "Specify a font explicitly via sources.font_path or --font."
                )

        for p in (missing_masters_root, draft_root):
            guard.assert_run_writable(p)
        _clean_directory(missing_masters_root)
        _clean_directory(draft_root)

        active_by_key, excluded_keys, preferred_folder_map = scan_en_serif_tree(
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
        db_records, _, schema_info = load_master_db(
            db_path=master_db,
            resolver=name_resolver,
            known_collab_names=set(),
            preferred_folder_map=preferred_folder_map,
            identity_fn=identity_fn,
        )
        va_map = load_va_translation_map(resolved["va_dict"])

        serif_resolver = SerifTextResolver(
            overrides_path=config.serif_overrides_path,
            dictionary_path=resolved["serif_dict"],
            character_text_dir=resolved["char_text_dir"],
        )

        jp_files: list[tuple[int, str, Path]] = []
        for path in discover_jp_textures(jp_dir, CHARA_SERIF_RE):
            parsed = parse_serif_filename(path.name)
            if parsed is not None:
                uid, var_int = parsed
                jp_files.append((uid, format_variant_key(var_int), path))
        jp_files.sort(key=lambda item: (item[0], 0 if item[1] == "base" else 1, item[1]))

        decisions: list[TriageDecision] = []

        for unit_id, var_key, jp_path in jp_files:
            tex_id = unit_id // 100
            var_label = variant_display_label(var_key)
            ident = (unit_id, var_key)
            in_excl = ident in excluded_keys

            try:
                jp_w, jp_h = read_png_dimensions(jp_path)
            except Exception as err:
                decisions.append(
                    TriageDecision(
                        texture_id=tex_id,
                        unit_id=unit_id,
                        variant=var_key,
                        variant_label=var_label,
                        filename=jp_path.name,
                        jp_path=jp_path,
                        jp_dimensions="0x0",
                        jp_palette=STYLE_UNKNOWN,
                        jp_sha256=sha256_file(jp_path),
                        unit_name="",
                        unit_name_jp="",
                        base_character="",
                        folder_name="Unknown",
                        rarity=None,
                        target_style=STYLE_PINK,
                        mapping_status="INVALID_PNG",
                        profile_status="NOT_CHECKED",
                        bucket=BUCKET_SPECIAL_STYLE,
                        reason=f"Unreadable JP Serif PNG: {err}",
                        in_excluded_dir=in_excl,
                    )
                )
                continue

            jp_dims = f"{jp_w}x{jp_h}"
            jp_sha = sha256_file(jp_path)
            record = db_records.get(tex_id)

            if record is None:
                decisions.append(
                    TriageDecision(
                        texture_id=tex_id,
                        unit_id=unit_id,
                        variant=var_key,
                        variant_label=var_label,
                        filename=jp_path.name,
                        jp_path=jp_path,
                        jp_dimensions=jp_dims,
                        jp_palette=STYLE_PINK,
                        jp_sha256=jp_sha,
                        unit_name="",
                        unit_name_jp="",
                        base_character="",
                        folder_name="Unknown",
                        rarity=None,
                        target_style=STYLE_PINK,
                        mapping_status="NO_METADATA",
                        profile_status="NOT_CHECKED",
                        bucket=BUCKET_SPECIAL_STYLE,
                        reason=f"Unit ID {unit_id} (texture {tex_id}) not found in master.db unit_data.",
                        in_excluded_dir=in_excl,
                    )
                )
                continue

            voice_jp = record.voice_jp
            voice_en = translate_va_name(voice_jp, va_map)
            folder_name = record.folder_name if record.folder_name and record.folder_name != "Unmapped" else f"unit_{unit_id}"

            # Resolve serif text metadata (also useful to display on EXISTING rows when known)
            text_res = serif_resolver.resolve(unit_id, var_key)

            existing_assets = active_by_key.get(ident, [])
            if existing_assets:
                decisions.append(
                    TriageDecision(
                        texture_id=tex_id,
                        unit_id=unit_id,
                        variant=var_key,
                        variant_label=var_label,
                        filename=jp_path.name,
                        jp_path=jp_path,
                        jp_dimensions=jp_dims,
                        jp_palette=STYLE_PINK,
                        jp_sha256=jp_sha,
                        unit_name=record.unit_name,
                        unit_name_jp=record.unit_name_jp,
                        base_character=record.base_character,
                        folder_name=folder_name,
                        rarity=record.rarity,
                        target_style=STYLE_PINK,
                        mapping_status="MAPPED" if text_res.resolved else "EXISTING_ONLY",
                        profile_status=record.profile_status,
                        bucket=BUCKET_EXISTING,
                        reason=f"Already present in active EN Serif tree ({existing_assets[0].relative_path}).",
                        source_en_path=existing_assets[0].path,
                        source_en_style=STYLE_PINK,
                        voice_jp=voice_jp,
                        voice_en=voice_en,
                        in_excluded_dir=in_excl,
                        name_source=record.name_source,
                        source_text_jp=text_res.jp_text,
                        target_text_en=text_res.en_text,
                        text_source=text_res.source if text_res.resolved else "",
                    )
                )
                continue

            # Copy JP reference into reports/Missing_Masters/<Character>/ for review
            missing_dest = missing_masters_root / folder_name / jp_path.name
            guard.assert_run_writable(missing_dest)
            missing_dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(jp_path, missing_dest)

            # Guardrail: NEVER silently render unmapped or raw Japanese serif text
            if not text_res.resolved:
                decisions.append(
                    TriageDecision(
                        texture_id=tex_id,
                        unit_id=unit_id,
                        variant=var_key,
                        variant_label=var_label,
                        filename=jp_path.name,
                        jp_path=jp_path,
                        jp_dimensions=jp_dims,
                        jp_palette=STYLE_PINK,
                        jp_sha256=jp_sha,
                        unit_name=record.unit_name,
                        unit_name_jp=record.unit_name_jp,
                        base_character=record.base_character,
                        folder_name=folder_name,
                        rarity=record.rarity,
                        target_style=STYLE_PINK,
                        mapping_status="UNMAPPED_TEXT",
                        profile_status=record.profile_status,
                        bucket=BUCKET_UNMAPPED_TEXT,
                        reason=text_res.reason,
                        voice_jp=voice_jp,
                        voice_en=voice_en,
                        missing_master_path=missing_dest,
                        in_excluded_dir=in_excl,
                        name_source=record.name_source,
                        source_text_jp=text_res.jp_text,
                        target_text_en="",
                        text_source="unmapped",
                    )
                )
                continue

            # Verified English serif text available -> render calibrated draft when enabled
            draft_path = draft_root / folder_name / jp_path.name
            did_draft = False
            if effective_render_drafts and resolved_font is not None:
                guard.assert_run_writable(draft_path)
                render_serif_png(
                    text=text_res.en_text,
                    width=jp_w,
                    height=jp_h,
                    font_path=resolved_font,
                    dst_path=draft_path,
                )
                did_draft = True

            reason = f"EN serif resolved via {text_res.source}."
            if did_draft:
                reason += " Calibrated Serif draft rendered into reports/Draft_Rendered/."

            decisions.append(
                TriageDecision(
                    texture_id=tex_id,
                    unit_id=unit_id,
                    variant=var_key,
                    variant_label=var_label,
                    filename=jp_path.name,
                    jp_path=jp_path,
                    jp_dimensions=jp_dims,
                    jp_palette=STYLE_PINK,
                    jp_sha256=jp_sha,
                    unit_name=record.unit_name,
                    unit_name_jp=record.unit_name_jp,
                    base_character=record.base_character,
                    folder_name=folder_name,
                    rarity=record.rarity,
                    target_style=STYLE_PINK,
                    mapping_status="MAPPED",
                    profile_status=record.profile_status,
                    bucket=BUCKET_MISSING_MASTER,
                    reason=reason,
                    output_path=draft_path if did_draft else None,
                    draft_rendered=did_draft,
                    voice_jp=voice_jp,
                    voice_en=voice_en,
                    missing_master_path=missing_dest,
                    in_excluded_dir=in_excl,
                    name_source=record.name_source,
                    source_text_jp=text_res.jp_text,
                    target_text_en=text_res.en_text,
                    text_source=text_res.source,
                )
            )

        # Post-run protected folder verification (Global/, Manual/, legacy Crunchyroll/)
        violations = guard.verify_snapshots_unchanged(pre_snapshots, allow_global_additions=False)
        if violations:
            raise ProtectedPathError("Protected folders were modified during Serif run(): " + "; ".join(violations))

        reports = _write_serif_reports(
            decisions=decisions,
            work_dir=work_dir,
            schema_info=schema_info,
            embed_images=effective_embed,
            serif_font_used=resolved_font,
        )
        unmapped_count = sum(1 for d in decisions if d.bucket == BUCKET_UNMAPPED_TEXT)
        cal_summary = (
            f"Serif scanned={len(decisions)}, unmapped_text={unmapped_count}, "
            f"drafts={sum(1 for d in decisions if d.draft_rendered)}"
        )
        if not jp_files:
            cal_summary = (
                f"WARNING: 0 files matching {self.filename_pattern} found under {jp_dir} (checked recursively)."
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
        fan_out: bool = False,
        move_files: bool = False,
        from_exact_dir: Optional[Path] = None,
        from_recolor_dir: Optional[Path] = None,
        from_draft_dir: Optional[Path] = None,
        allow_network: bool = True,
    ) -> PromoteResult:
        """Promote approved Serif PNGs into pure provenance folders (strictly ZERO fan-out)."""
        del fan_out  # Zero cross-alt / zero cross-variant cloning for Serif
        en_dir = config.active_en_path_for("serif")
        if en_dir is None or not en_dir.is_dir():
            raise FileNotFoundError(f"Active EN Serif directory not found: {en_dir}")

        out_cfg = config.outputs
        ensure_safe_subdirs(
            en_dir,
            (out_cfg.global_subdir, out_cfg.manual_subdir, out_cfg.recolor_subdir, out_cfg.reimage_subdir),
        )
        guard = ProtectedFolderGuard(
            en_dir,
            global_subdir=out_cfg.global_subdir,
            manual_subdir=out_cfg.manual_subdir,
            readonly_fallback_subdirs=("Crunchyroll",),
        )
        pre_snapshots = guard.capture_protected_snapshots()

        resolved = self._resolve_inputs(config, allow_network=allow_network)
        master_db = resolved["master_db"]
        assert master_db is not None

        work_dir = config.work_path_for("serif")
        exact_src = from_exact_dir or (work_dir / "Staged_Exact_Match")
        recolor_src = from_recolor_dir or (work_dir / "Needs_Review_Recolored")
        draft_src = from_draft_dir or (work_dir / "reports" / "Draft_Rendered")

        global_root = en_dir / out_cfg.global_subdir
        recolor_root = en_dir / out_cfg.recolor_subdir
        reimage_root = en_dir / out_cfg.reimage_subdir

        active_by_key, _, preferred_folder_map = scan_en_serif_tree(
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
        db_records, _, _ = load_master_db(
            db_path=master_db,
            resolver=name_resolver,
            known_collab_names=set(),
            preferred_folder_map=preferred_folder_map,
            identity_fn=identity_fn,
        )

        result = PromoteResult()
        claimed_keys = set(active_by_key.keys())

        stages = [
            (exact_src, global_root, True, result.promoted_global),
            (recolor_src, recolor_root, False, result.promoted_recolor),
            (draft_src, reimage_root, False, result.promoted_reimage),
        ]

        for src_dir, dest_root, is_global_add_only, bucket_list in stages:
            if not src_dir.exists():
                continue
            for png_path in sorted(src_dir.rglob("*.png")):
                parsed = parse_serif_filename(png_path.name)
                if parsed is None:
                    continue
                unit_id, var_int = parsed
                var_key = format_variant_key(var_int)
                ident = (unit_id, var_key)
                if ident in claimed_keys:
                    result.skipped.append((png_path, "Serif (unit_id, variant) already exists in active EN tree"))
                    continue

                record = db_records.get(unit_id // 100)
                folder_name = (
                    record.folder_name
                    if record is not None and record.folder_name and record.folder_name != "Unmapped"
                    else f"unit_{unit_id}"
                )
                dest_path = dest_root / folder_name / png_path.name
                if dest_path.exists():
                    result.skipped.append((png_path, f"Destination already exists: {dest_path}"))
                    continue

                guard.assert_promote_writable(dest_path, allow_global_add_only=is_global_add_only)
                if apply_changes:
                    dest_path.parent.mkdir(parents=True, exist_ok=True)
                    if move_files:
                        shutil.move(str(png_path), str(dest_path))
                    else:
                        shutil.copy2(png_path, dest_path)

                claimed_keys.add(ident)
                bucket_list.append((png_path, dest_path))

        violations = guard.verify_snapshots_unchanged(pre_snapshots, allow_global_additions=apply_changes)
        if violations:
            raise ProtectedPathError("Protected folder violation during Serif promote(): " + "; ".join(violations))

        return result

    def approve_single(
        self,
        config: QuriaConfig,
        decision: TriageDecision,
        *,
        move_file: bool = False,
    ) -> Path:
        """Promote a single reviewed Serif draft directly from the GUI preview pane."""
        en_dir = config.active_en_path_for("serif")
        if en_dir is None or not en_dir.is_dir():
            raise FileNotFoundError(f"Active EN Serif directory not found: {en_dir}")
        if decision.output_path is None or not decision.output_path.is_file():
            raise FileNotFoundError(f"No staged output file exists for {decision.filename}.")

        out_cfg = config.outputs
        guard = ProtectedFolderGuard(
            en_dir,
            global_subdir=out_cfg.global_subdir,
            manual_subdir=out_cfg.manual_subdir,
            readonly_fallback_subdirs=("Crunchyroll",),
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
            raise ValueError(f"Cannot auto-approve Serif item in bucket {decision.bucket!r}.")

        dest_path = dest_root / decision.folder_name / decision.filename
        guard.assert_promote_writable(dest_path, allow_global_add_only=allow_global)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        if move_file:
            shutil.move(str(decision.output_path), str(dest_path))
        else:
            shutil.copy2(decision.output_path, dest_path)
        return dest_path

    def reject_staged(self, config: QuriaConfig, staged_path: Path) -> None:
        """Remove a staged Serif file from serif work_dir (protected folders blocked)."""
        en_dir = config.active_en_path_for("serif")
        if en_dir is not None:
            guard = ProtectedFolderGuard(
                en_dir,
                global_subdir=config.outputs.global_subdir,
                manual_subdir=config.outputs.manual_subdir,
                readonly_fallback_subdirs=("Crunchyroll",),
            )
            guard.assert_deletable(staged_path)
        resolved = staged_path.resolve()
        work_root = config.work_path_for("serif").resolve()
        if work_root not in resolved.parents:
            raise ProtectedPathError(f"Refusing to delete file outside Serif work_dir: {resolved}")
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
            work_dir=config.work_path_for("serif"),
            jp_dir=jp_dir,
            embed_images=effective_embed,
            output_html=output_html,
            module_label="Serif",
        )

    def validate(
        self,
        config: QuriaConfig,
        *,
        check_git_clean: bool = True,
        allow_network: bool = True,
    ) -> ValidationSummary:
        en_dir = config.active_en_path_for("serif")
        if en_dir is None or not en_dir.is_dir():
            raise FileNotFoundError(f"Active EN Serif directory not found: {en_dir}")
        resolved = self._resolve_inputs(config, allow_network=allow_network)
        jp_dir = resolved["jp_dir"]
        assert jp_dir is not None
        return validate_serif_run(
            active_en_dir=en_dir,
            work_dir=config.work_path_for("serif"),
            jp_dir=jp_dir,
            global_subdir=config.outputs.global_subdir,
            manual_subdir=config.outputs.manual_subdir,
            excluded_release_dirs=config.options.excluded_release_dirs,
            check_git_clean=check_git_clean,
        )
