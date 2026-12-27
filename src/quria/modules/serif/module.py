"""Serif texture review, lossless staging and variant-specific replacement drafts."""

from __future__ import annotations

import configparser
import csv
import re
import shutil
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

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
    STYLE_PINK,
    STYLE_UNKNOWN,
    DatabaseSchemaInfo,
    detect_db_schema,
    load_master_db,
    open_sqlite_readonly,
)
from quria.core.fetcher import AssetFetcher
from quria.core.gallery import build_previews_from_manifest, render_gallery_html
from quria.core.guards import (
    ProtectedFolderGuard,
    ProtectedPathError,
    ensure_safe_subdirs,
    sha256_file,
)
from quria.core.name_resolver import (
    NameResolver,
    load_va_translation_map,
    translate_va_name,
)
from quria.core.plugin import (
    BUCKET_EXACT_MATCH,
    BUCKET_EXISTING,
    BUCKET_MISSING_MASTER,
    BUCKET_SPECIAL_STYLE,
    BUCKET_UNMAPPED_TEXT,
    PromoteResult,
    RunResult,
    TextureModule,
    TriageDecision,
)
from quria.core.recolor import PIL_AVAILABLE, read_png_dimensions
from quria.core.validator import (
    ValidationSummary,
    read_manifest,
    validate_serif_run,
    verify_serif_output,
)
from quria.modules.name.identity import make_identity_resolver
from quria.modules.serif.assets import (
    CHARA_SERIF_RE,
    ORGANIZED,
    external_references,
    format_variant_key,
    parse_serif_filename,
    scan_en_serif_tree,
    variant_display_label,
)
from quria.modules.serif.dimensions import (
    centered,
    measure,
    read_rgba,
    review_transform_details,
    visible_box,
)
from quria.modules.serif.layout import (
    SerifFitError,
    render_serif_png,
    resolve_serif_font,
)
from quria.modules.serif.text_resolver import SerifTextResolver


def github_raw_url(path: Optional[Path]) -> str:
    """Build a raw GitHub URL from local .git/HEAD and .git/config only; never contacts GitHub."""
    if path is None:
        return ""
    try:
        resolved = Path(path).resolve()
        for root in (resolved.parent, *resolved.parents):
            git_dir = root / ".git"
            head_path, config_path = git_dir / "HEAD", git_dir / "config"
            if not (head_path.is_file() and config_path.is_file()):
                continue
            head = head_path.read_text(encoding="utf-8").strip()
            if not head.startswith("ref: refs/heads/"):
                return ""
            branch_name = head.removeprefix("ref: refs/heads/").strip()
            parser = configparser.ConfigParser(interpolation=None)
            parser.read(config_path, encoding="utf-8")
            remote = parser.get('remote "origin"', "url", fallback="").strip()
            remote = remote.removesuffix(".git")
            match = re.fullmatch(
                r"(?:https?://github\.com/|git@github\.com:|ssh://git@github\.com/)([^/]+)/([^/]+)/?",
                remote,
                flags=re.IGNORECASE,
            )
            if not match:
                return ""
            owner, repository = match.groups()
            relative = resolved.relative_to(root).as_posix()
            encoded_path = "/".join(quote(segment, safe="") for segment in relative.split("/"))
            encoded_branch = quote(branch_name, safe="/")
            return f"https://raw.githubusercontent.com/{owner}/{repository}/{encoded_branch}/{encoded_path}"
    except (OSError, ValueError, configparser.Error):
        return ""
    return ""



_SERIF_PROVENANCE_LABELS: dict[str, str] = {
    "External": "External Global Datamine",
    "Crunchyroll": "Patch — Crunchyroll/ (Legacy Fallback)",
    "Global": "Patch — Global/ (Installed)",
    "Root": "Patch — Root Manual (Alpha/Serif/)",
}


def _serif_source_label(kind: str) -> str:
    if not kind:
        return ""
    return _SERIF_PROVENANCE_LABELS.get(kind, f"Patch — {kind}/ (Installed)")


def _clean_directory(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)


def resolve_character_text_dir(config: QuriaConfig, name_dict_path: Optional[Path]) -> Optional[Path]:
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
    audit_summary: str,
    serif_font_used: Optional[Path] = None,
    reference_audit: bool = False,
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
    manifest_fields.extend([
        "active_en_path", "active_en_label", "active_en_dimensions",
        "active_en_local_path", "active_en_repo_url",
        "reference_path", "reference_origin", "reference_label", "reference_dimensions",
        "reference_local_path", "reference_repo_url",
        "en_dimensions", "dimension_action",
        "padded", "padding_offset", "ink_bbox", "suspected_two_line", "scale_x", "scale_x_percent",
        "resize_scale", "resize_percent", "height_ratio", "height_ratio_percent", "limit_exceeded",
        "scale_warning", "font_size", "font_path", "fallback_fonts", "missing_glyphs",
        "output_sha256", "visible_ink_bbox",
        "en_source_label", "problem", "proposal", "source_sha256",
        "jp_local_path", "source_en_local_path", "output_local_path",
        "jp_repo_url", "source_en_repo_url", "output_repo_url",
    ])
    with manifest_path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=manifest_fields)
        writer.writeheader()
        for dec in decisions:
            row = {key: getattr(dec, key, "") for key in manifest_fields}
            squash = float(getattr(dec, "scale_x", 1.0) or 1.0)
            resize = float(getattr(dec, "resize_scale", 1.0) or 1.0)
            height_ratio = float(getattr(dec, "height_ratio", 1.0) or 1.0)
            row.update(
                scale_x_percent=f"{squash * 100:.1f}%",
                resize_percent=f"{resize * 100:.1f}%",
                height_ratio_percent=f"{height_ratio * 100:.1f}%",
                scale_warning=(squash < 0.70 or height_ratio < 1.00),
                limit_exceeded=bool(getattr(dec, "limit_exceeded", False)),
                output_sha256=sha256_file(dec.output_path) if dec.output_path else "",
                jp_local_path=str(dec.jp_path.resolve()) if dec.jp_path else "",
                source_en_local_path=str(dec.source_en_path.resolve()) if dec.source_en_path else "",
                active_en_local_path=str(dec.active_en_path.resolve()) if dec.active_en_path else "",
                reference_local_path=str(dec.reference_path.resolve()) if dec.reference_path else "",
                output_local_path=str(dec.output_path.resolve()) if dec.output_path else "",
                jp_repo_url=github_raw_url(dec.jp_path),
                source_en_repo_url=github_raw_url(dec.source_en_path),
                active_en_repo_url=github_raw_url(dec.active_en_path),
                reference_repo_url=github_raw_url(dec.reference_path),
                output_repo_url=github_raw_url(dec.output_path),
            )
            writer.writerow(row)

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
    unmapped_items = [d for d in decisions if d.bucket == BUCKET_UNMAPPED_TEXT
                      or d.suspected_two_line or getattr(d, "limit_exceeded", False)
                      or d.mapping_status in {"DIMENSION_MISMATCH", "TEXT_TOO_LONG", "EMPTY_DRAFT"}]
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
            "mapping_status",
            "suspected_two_line",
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
                    "en_text": dec.target_text_en,
                    "mapping_status": dec.mapping_status,
                    "suspected_two_line": dec.suspected_two_line,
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

    installed_count = sum(1 for d in decisions if d.active_en_path is not None)
    origins = ", ".join(sorted({d.reference_origin for d in decisions if d.reference_origin})) or "none"
    lines = [
        f"# {APP_BRANDING} — Serif Coverage Report",
        "",
        f"- Generated: `{timestamp}`",
        f"- Detected DB Schema: `{schema_info.schema_kind}`",
        f"- Audit mode: `{'reference_audit' if reference_audit else 'incremental'}`",
        f"- Pillow available: `{PIL_AVAILABLE}`",
        f"- Total JP datamined Serif textures scanned: **{len(decisions)}**",
        f"- Active EN already installed: **{installed_count}**",
        f"- Reference provenance: **{origins}**",
        (
            f"- Serif draft renderer: **{draft_count}** rendered into `reports/Draft_Rendered/` "
            f"(font: `{serif_font_used.name if serif_font_used else 'none'}`)"
        ),
        f"- Unmapped Serif text guardrail hits: **{len(unmapped_items)}** (fill `unmapped_serifs.csv` or `serif_overrides.json`)",
        "",
        "## JP and EN pairs",
        "",
        audit_summary,
        "",
        "See [dimension_audit.csv](dimension_audit.csv) for every source. Two-line flags overlap the size counts.",
        "",
        "## Triage Summary",
        "",
        "| Bucket | Count | Action / Destination |",
        "|---|---:|---|",
        f"| EXISTING | {counts[BUCKET_EXISTING]} | Matching organized EN assets |",
        f"| EXACT_MATCH | {counts[BUCKET_EXACT_MATCH]} | Lossless staging (`Staged_Exact_Match/`) -> promote add-only to `Global/` |",
        f"| `{BUCKET_MISSING_MASTER}` | {counts[BUCKET_MISSING_MASTER]} | Verified EN serif mapped ({draft_count} rendered in `reports/Draft_Rendered/`) -> promote to `Re_Image/` (zero fan-out) |",
        f"| `{BUCKET_UNMAPPED_TEXT}` | {counts[BUCKET_UNMAPPED_TEXT]} | Guardrail blocked (never renders raw JP or `catch_copy`); JP ref in `reports/Missing_Masters/` & template in `unmapped_serifs.csv` |",
        f"| `{BUCKET_SPECIAL_STYLE}` | {counts[BUCKET_SPECIAL_STYLE]} | Transformed official art (`Squeezed_Review/` / `Unwrapped_Review/`) -> `Re_Fit/`; manual/review items logged |",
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
    with manifest_path.open(encoding="utf-8-sig", newline="") as stream:
        gallery_items = list(csv.DictReader(stream))
    render_gallery_html(
        items=gallery_items,
        gallery_path=gallery_path,
        embed_images=embed_images,
        module_label="Serif",
        schema_label=schema_info.schema_kind,
    )

    return {
        "manifest": manifest_path,
        "dimension_audit": reports_dir / "dimension_audit.csv",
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
        local_jp = config.jp_source_for("serif").resolved_local_path(config.base_dir)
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
                        f"Point outputs.active_en_dir to '{en_dir.parent}' to include root manual PNGs "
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
        sdict_local = config.serif_dictionary_path
        if sdict_local is not None and (sdict_local.is_file() or config.sources.serif_dictionary.local_path.strip()):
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
        char_dir = resolve_character_text_dir(config, name_dict_local)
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
        *,
        require_jp: bool = True,
        require_db: bool = True,
    ) -> dict[str, Optional[Path]]:
        work_dir = config.work_path_for("serif")
        active = config.active_en_path_for("serif")
        external = config.global_serif_reference_path
        serif_ref_raw = config.resolve_path(config.sources.serif_reference_root)
        jp = config.jp_source_for("serif").resolved_local_path(config.base_dir)
        for root in (active, external, serif_ref_raw, jp):
            if root and (root == work_dir or root in work_dir.parents or work_dir in root.parents):
                raise ProtectedPathError(f"Serif staging overlaps an input folder: {root}")
        for ext_candidate in (external, serif_ref_raw):
            if active and ext_candidate and (
                active == ext_candidate or active in ext_candidate.parents or ext_candidate in active.parents
            ):
                raise ProtectedPathError("External Serif references must be separate from active EN.")
        fetcher = AssetFetcher(cache_dir=work_dir / "cache")
        base_dir = config.base_dir

        db_spec = config.sources.master_db
        has_db_cfg = bool((db_spec.local_path or "").strip() or (db_spec.cdn_url or "").strip())
        db_res = fetcher.resolve_file(
            db_spec, base_dir, "master.db", required=require_db, allow_network=allow_network
        ) if (require_db or has_db_cfg) else None

        jp_spec = config.jp_source_for("serif")
        has_jp_cfg = bool((jp_spec.local_path or "").strip() or (jp_spec.cdn_url or "").strip())
        jp_res = fetcher.resolve_directory(
            jp_spec, base_dir, "jp_serif_textures", required=require_jp, allow_network=allow_network
        ) if (require_jp or has_jp_cfg) else None

        names_res = fetcher.resolve_file(
            config.sources.name_dictionary, base_dir, "1_Names.txt", required=False, allow_network=allow_network
        )
        va_res = fetcher.resolve_file(
            config.sources.va_dictionary, base_dir, "2_Voice Actress.txt", required=False, allow_network=allow_network
        )
        unit_fb_res = fetcher.resolve_file(
            config.sources.unit_names_fallback, base_dir, "unit_names.txt", required=False, allow_network=allow_network
        )
        spec = config.sources.serif_dictionary
        serif_dict = config.serif_dictionary_path
        if spec.local_path.strip() or spec.cdn_url.strip():
            result = fetcher.resolve_file(
                spec, base_dir, "serif_dictionary.csv", required=False, allow_network=allow_network
            )
            serif_dict = result.path if result else None
        if require_db:
            assert db_res is not None
        if require_jp:
            assert jp_res is not None
        name_dict_path = names_res.path if names_res else None
        return {
            "master_db": db_res.path if db_res else None,
            "jp_dir": jp_res.path if jp_res else None,
            "name_dict": name_dict_path,
            "va_dict": va_res.path if va_res else None,
            "unit_names": unit_fb_res.path if unit_fb_res else None,
            "serif_dict": serif_dict,
            "char_text_dir": resolve_character_text_dir(config, name_dict_path),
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
        del apply_stage, recolor  # Serif always stages eligible matches inside its isolated workspace.
        en_dir = config.active_en_path_for("serif")
        if en_dir is None or not en_dir.is_dir():
            raise FileNotFoundError(
                f"Active EN Serif directory not configured or moved/missing: {en_dir}. "
                "Update outputs.active_en_dir in config.json."
            )

        out_cfg = config.outputs
        ensure_safe_subdirs(
            en_dir,
            (
                out_cfg.global_subdir,
                out_cfg.manual_subdir,
                out_cfg.recolor_subdir,
                out_cfg.refit_subdir,
                out_cfg.reimage_subdir,
            ),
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
            resolved_font = resolve_serif_font(config.serif_font_file_path)
            if resolved_font is None:
                raise FileNotFoundError(
                    "Could not locate Georgia Bold, DejaVuSerif-Bold, LiberationSerif-Bold, or fallback Bold font. "
                    "Specify a font explicitly via sources.font_path or --font."
                )

        exact_root = work_dir / "Staged_Exact_Match"
        squeeze_root = reports_dir / "Squeezed_Review"
        unwrap_root = reports_dir / "Unwrapped_Review"
        for p in (missing_masters_root, draft_root, exact_root, squeeze_root, unwrap_root):
            guard.assert_run_writable(p)
            if p.resolve() != p:
                raise ProtectedPathError(f"Unexpected stage location: {p}")
            _clean_directory(p)
        reports_dir.mkdir(parents=True, exist_ok=True)
        external = external_references(config.global_serif_reference_path)
        audit = []

        active_by_key, excluded_keys, preferred_folder_map = scan_en_serif_tree(
            en_root=en_dir,
            global_subdir=out_cfg.global_subdir,
            manual_subdir=out_cfg.manual_subdir,
            recolor_subdir=out_cfg.recolor_subdir,
            refit_subdir=out_cfg.refit_subdir,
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

        is_reference_audit = config.reference_audit_for("serif")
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
            target = (jp_w, jp_h)
            active_assets = active_by_key.get(ident, [])
            candidates = [(a.provenance, a.path) for a in active_assets]
            candidates.extend(("External", path) for path in external.get(ident, []))
            paths = {}
            fits = {}
            for kind, path in candidates:
                paths.setdefault(kind, path)
                image = read_rgba(path)
                fit = measure(image, target)
                fits[path] = fit
                transform = review_transform_details(image, target) if fit.action not in {"EXACT", "PAD", "REFRAME"} else None
                canvas = ("EXACT" if image.size == target else
                          "SMALLER" if image.width <= jp_w and image.height <= jp_h else "LARGER")
                audit.append({
                    "filename": jp_path.name, "source": kind, "path": path, "jp_dimensions": jp_dims,
                    "en_dimensions": f"{image.width}x{image.height}", "canvas": canvas, "ink_bbox": fit.box,
                    "dimension_action": fit.action, "suspected_two_line": fit.two_line,
                    "scale_x": transform.scale_x if transform and transform.image is not None else fit.scale,
                    "resize_scale": transform.resize_scale if transform and transform.image is not None else 1.0,
                    "height_ratio": transform.height_ratio if transform and transform.image is not None else 1.0,
                    "limit_exceeded": transform.limit_exceeded if transform and transform.image is not None else False,
                    "visible_ink_bbox": str(visible_box(image)),
                })
            active_asset = next((a for a in active_assets if a.provenance in ORGANIZED), None)
            active = active_asset.path if active_asset else None
            active_label = _serif_source_label(active_asset.provenance) if active_asset else ""
            active_dims = f"{active_asset.width}x{active_asset.height}" if active_asset else ""
            ref_kind = next((k for k in ("External", "Crunchyroll", "Global") if k in paths), "")
            ref = paths.get(ref_kind) if ref_kind else None
            ref_label = _serif_source_label(ref_kind) if ref_kind else ""
            ref_dims = f"{fits[ref].size[0]}x{fits[ref].size[1]}" if ref is not None else ""
            origin = ("EXTERNAL_GLOBAL" if ref_kind == "External" else "REPO_GLOBAL_FALLBACK") if ref else ""
            record = db_records.get(tex_id)

            human_source = paths.get("Manual") or paths.get("Root")
            if active and not is_reference_audit:
                source = active
                source_kind = active_asset.provenance if active_asset else ""
            elif ref is not None:
                source = ref
                source_kind = ref_kind
            else:
                source = human_source
                source_kind = "Manual" if "Manual" in paths else ("Root" if "Root" in paths else "")
            if record is None and source is None:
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

            voice_jp = record.voice_jp if record else ""
            voice_en = translate_va_name(voice_jp, va_map)
            folder_name = (record.folder_name if record and record.folder_name and record.folder_name != "Unmapped"
                           else f"unit_{unit_id}")

            # Resolve serif text metadata (also useful to display on EXISTING rows when known)
            text_res = serif_resolver.resolve(unit_id, var_key)

            dec = TriageDecision(
                texture_id=tex_id, unit_id=unit_id, variant=var_key, variant_label=var_label,
                filename=jp_path.name, jp_path=jp_path, jp_dimensions=jp_dims, jp_palette=STYLE_PINK,
                jp_sha256=jp_sha, unit_name=record.unit_name if record else "",
                unit_name_jp=record.unit_name_jp if record else "",
                base_character=record.base_character if record else "", folder_name=folder_name,
                rarity=record.rarity if record else None,
                target_style=STYLE_PINK, profile_status=record.profile_status if record else "NO_METADATA", voice_jp=voice_jp,
                voice_en=voice_en, in_excluded_dir=in_excl, name_source=record.name_source if record else "",
                source_text_jp=text_res.jp_text, target_text_en=text_res.en_text,
                text_source=text_res.source if text_res.resolved else "",
                active_en_path=active, active_en_label=active_label, active_en_dimensions=active_dims,
                reference_path=ref, reference_origin=origin, reference_label=ref_label, reference_dimensions=ref_dims,
                mapping_status="MAPPED" if text_res.resolved else "UNMAPPED_TEXT",
                bucket=BUCKET_MISSING_MASTER if text_res.resolved else BUCKET_UNMAPPED_TEXT,
                reason=text_res.reason,
            )
            decisions.append(dec)
            dec.problem = "MISSING_EN_ASSET"
            dec.proposal = "Supply verified EN Serif text and rerun to create a Re_Image draft."
            if source:
                fit = fits[source]
                kind = source_kind or next(k for k, path in candidates if path == source)
                is_official_source = kind in {"External", "Crunchyroll", "Global"}
                dec.en_source_label = _serif_source_label(kind)
                dec.source_sha256 = sha256_file(source)
                dec.visible_ink_bbox = str(visible_box(read_rgba(source)))
                dec.source_en_path = source
                dec.en_dimensions = f"{fit.size[0]}x{fit.size[1]}"
                dec.ink_bbox = str(fit.box)
                dec.dimension_action = fit.action
                dec.suspected_two_line = fit.two_line
                dec.mapping_status = "MAPPED" if text_res.resolved else "IMAGE_ONLY"
                dec.reason = f"{fit.action} from {source.parent.name}/{source.name}."
                dec.problem = {
                    "EXACT": "EXACT_MATCH", "PAD": "LOSSLESS_PAD", "REFRAME": "LOSSLESS_PAD",
                    "SQUEEZE": "WIDTH_SQUEEZE", "DIMENSION_MISMATCH": "DIMENSION_MISMATCH",
                }.get(fit.action, fit.action)
                override = text_res.source == "serif_override" and text_res.resolved
                if override:
                    if fit.action == "DIMENSION_MISMATCH":
                        dec.mapping_status = fit.action
                    dec.bucket = BUCKET_SPECIAL_STYLE
                    dec.proposal = "Review the explicit correction as a Re_Image draft."
                elif not is_official_source:
                    # Human-authored (Manual/, Root) or already-derived (Re_Fit/, Re_Image/, Re_Color/)
                    # assets must NEVER enter Staged_Exact_Match/ (-> Global/) or Re_Fit/.
                    if kind == "Root":
                        dec.bucket = BUCKET_SPECIAL_STYLE
                        dec.mapping_status = (
                            "ROOT_MANUAL"
                            if (fit.size == target and not fit.two_line)
                            else (fit.action if not fit.two_line or fit.action == "DIMENSION_MISMATCH" else "TWO_LINE")
                        )
                        dec.problem = "UNORGANIZED_ROOT_MANUAL"
                        dec.proposal = "Move loose fan-made PNG into Manual/ (never Global/ or Re_Fit/)."
                        dec.reason = f"Loose root PNG ({source.name}) cannot enter Global/ or Re_Fit/; move to Manual/."
                        continue
                    if kind == "Manual":
                        if fit.size == target and not fit.two_line:
                            dec.bucket = BUCKET_EXISTING
                            dec.problem = "EXISTING_MANUAL"
                            dec.proposal = "Preserved in Manual/ (strictly read-only)."
                            dec.reason = f"Existing human-authored asset in Manual/ ({source.name})."
                            continue
                        dec.bucket = BUCKET_SPECIAL_STYLE
                        dec.mapping_status = fit.action if not fit.two_line or fit.action == "DIMENSION_MISMATCH" else "TWO_LINE"
                        dec.problem = "TWO_LINE_NEEDS_RERENDER" if fit.two_line else "MANUAL_DIMENSION_MISMATCH"
                        dec.proposal = "Manual/ asset is strictly read-only; inspect or supply serif_overrides.json for a Re_Image draft."
                        if fit.two_line:
                            dec.reason += " Suspected two-line Manual asset held for review."
                    elif fit.action == "EXACT" and not fit.two_line and source == active and not is_reference_audit:
                        dec.bucket = BUCKET_EXISTING
                        continue
                    else:
                        dec.bucket = BUCKET_SPECIAL_STYLE
                        dec.mapping_status = fit.action if not fit.two_line or fit.action == "DIMENSION_MISMATCH" else "TWO_LINE"
                        dec.problem = "TWO_LINE_NEEDS_RERENDER" if fit.two_line else dec.problem
                        dec.proposal = "Installed derived asset does not match JP dimensions; inspect or re-render via serif_overrides.json."
                else:
                    reviewed = review_transform_details(read_rgba(source), target)
                    if not fit.two_line and fit.action in {"EXACT", "PAD", "REFRAME"}:
                        reviewed = None  # Lossless Global candidates always take priority over cleanup.
                    if reviewed is not None and reviewed.image is not None:
                        dec.bucket = BUCKET_SPECIAL_STYLE
                        dec.dimension_action = reviewed.action
                        dec.problem = "OVER_LIMIT_PROPOSAL" if reviewed.limit_exceeded else reviewed.action
                        dec.scale_x = reviewed.scale_x
                        dec.resize_scale = reviewed.resize_scale
                        dec.height_ratio = reviewed.height_ratio
                        dec.limit_exceeded = reviewed.limit_exceeded
                        dec.proposal = (
                            "Visual proposal is below the automatic fit floor; inspect manually. Bulk promotion is held."
                            if reviewed.limit_exceeded else
                            "Review transformed artwork for Re_Fit promotion."
                        )
                        dec.reason = {
                            "TWO_LINE_UNWRAPPED": "Separated two-line artwork staged as a single line for Re_Fit review.",
                            "WIDTH_SQUEEZE": "Width-only squash staged for Re_Fit review.",
                            "EDGE_CLEANED": "Isolated edge residue cleaned and staged for Re_Fit review.",
                            "ENLARGED": "EN ink enlarged proportionally to the full JP canvas height for Re_Fit review.",
                            "RESIZED": "EN ink resized proportionally to the full JP canvas height for Re_Fit review.",
                            "OVER_LIMIT_PROPOSAL": "Fit exceeds the 10% width / 50% height floor; visual proposal retained for manual Re_Fit review.",
                        }.get(reviewed.action, "Transformed EN artwork staged for Re_Fit review.")
                        dest_root = unwrap_root if reviewed.action == "TWO_LINE_UNWRAPPED" else squeeze_root
                        dest = dest_root / folder_name / jp_path.name
                        guard.assert_run_writable(dest)
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        reviewed.image.save(dest)
                        dec.output_path = dest
                        continue
                    elif fit.two_line or fit.action in {"EMPTY", "DIMENSION_MISMATCH"}:
                        dec.bucket = BUCKET_SPECIAL_STYLE
                        dec.mapping_status = fit.action if not fit.two_line or fit.action == "DIMENSION_MISMATCH" else "TWO_LINE"
                        dec.problem = "TWO_LINE_NEEDS_RERENDER" if fit.two_line else dec.problem
                        dec.proposal = "Supply verified EN text to render a single-line Re_Image draft."
                        if fit.two_line:
                            dec.reason += " Suspected two-line original held for review."
                    elif not record:
                        dec.bucket = BUCKET_SPECIAL_STYLE
                        dec.mapping_status = "NO_METADATA"
                        dec.reason += " Unit missing from master.db."
                        continue
                    elif fit.action == "EXACT" and source == active and not is_reference_audit:
                        dec.bucket = BUCKET_EXISTING
                        continue
                    elif fit.action in {"PAD", "REFRAME"} and not config.options.pad_canvas:
                        dec.bucket = BUCKET_SPECIAL_STYLE
                        dec.reason += " Canvas padding disabled."
                        continue
                    else:
                        dec.bucket = BUCKET_EXACT_MATCH
                        dest = exact_root / folder_name / jp_path.name
                        guard.assert_run_writable(dest)
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        if fit.action == "EXACT":
                            shutil.copyfile(source, dest)
                        else:
                            centered(read_rgba(source), fit, target).save(dest)
                            dec.padded = True
                            dec.padding_offset = str(fit.offset(target))
                        dec.scale_x = 1.0
                        dec.resize_scale = 1.0
                        dec.height_ratio = 1.0
                        dec.output_path = dest
                        continue
            else:
                missing_dest = missing_masters_root / folder_name / jp_path.name
                guard.assert_run_writable(missing_dest)
                missing_dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(jp_path, missing_dest)
                dec.missing_master_path = missing_dest

            if not record:
                continue
            if source and text_res.source not in {"serif_override", "serif_dictionary"}:
                continue
            if text_res.resolved and resolved_font:
                draft_path = draft_root / folder_name / jp_path.name
                guard.assert_run_writable(draft_path)
                try:
                    meta = render_serif_png(text_res.en_text, jp_w, jp_h, resolved_font, draft_path)
                except SerifFitError as err:
                    dec.reason += f" {err}"
                    dec.bucket = BUCKET_SPECIAL_STYLE
                    dec.mapping_status = "EMPTY_DRAFT"
                    dec.problem = "EMPTY_DRAFT"
                    dec.proposal = "No visible glyphs were rendered; verify the selected font and source text."
                    continue
                dec.target_text_en = meta["lines"][0]
                dec.scale_x = meta["scale_x"]
                dec.resize_scale = meta["resize_scale"]
                dec.height_ratio = meta["height_ratio"]
                dec.limit_exceeded = meta["limit_exceeded"]
                dec.dimension_action = meta["action"]
                dec.font_size = meta["font_size"]
                dec.font_path = str(resolved_font)
                dec.fallback_fonts = ", ".join(meta.get("fallback_fonts") or [])
                dec.missing_glyphs = "".join(meta.get("missing_glyphs") or [])
                dec.output_path = draft_path
                dec.draft_rendered = True
                dec.problem = "OVER_LIMIT_PROPOSAL" if meta["limit_exceeded"] else dec.problem
                dec.proposal = (
                    "Visual proposal is below the automatic fit floor; inspect manually. Bulk promotion is held."
                    if meta["limit_exceeded"] else
                    "Review the verified single-line draft for Re_Image promotion."
                )
                dec.reason += f" Single-line draft from {text_res.source}."

        with (reports_dir / "dimension_audit.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=(
                "filename", "source", "path", "jp_dimensions", "en_dimensions", "canvas", "ink_bbox",
                "dimension_action", "suspected_two_line", "scale_x", "resize_scale",
                "height_ratio", "limit_exceeded", "visible_ink_bbox",
            ))
            writer.writeheader()
            writer.writerows(audit)

        # Post-run protected folder verification (Global/, Manual/, legacy Crunchyroll/)
        violations = guard.verify_snapshots_unchanged(pre_snapshots, allow_global_additions=False)
        if violations:
            raise ProtectedPathError("Protected folders were modified during Serif run(): " + "; ".join(violations))

        actions = Counter(row["dimension_action"] for row in audit)
        audit_summary = (
            f"{len(audit)} pairs, {len({row['filename'] for row in audit})} matched variants. "
            + ", ".join(f"{action}={actions[action]}" for action in (
                "EXACT", "PAD", "REFRAME", "SQUEEZE", "DIMENSION_MISMATCH", "EMPTY"
            ))
            + f". Suspected two-line={sum(row['suspected_two_line'] for row in audit)}."
        )
        reports = _write_serif_reports(
            audit_summary=audit_summary,
            decisions=decisions,
            work_dir=work_dir,
            schema_info=schema_info,
            embed_images=effective_embed,
            serif_font_used=resolved_font,
            reference_audit=is_reference_audit,
        )
        unmapped_count = sum(1 for d in decisions if d.bucket == BUCKET_UNMAPPED_TEXT)
        cal_summary = (
            f"Serif scanned={len(decisions)}, unmapped_text={unmapped_count}, "
            f"drafts={sum(1 for d in decisions if d.draft_rendered)}. {audit_summary}"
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
        from_refit_dir: Optional[Path] = None,
        from_draft_dir: Optional[Path] = None,
        allow_network: bool = True,
        include_over_limit: bool = False,
        _selected: Optional[Path] = None,
    ) -> PromoteResult:
        """Promote approved Serif PNGs into pure provenance folders (strictly ZERO fan-out)."""
        del fan_out, from_recolor_dir  # Serif never clones or recolors.
        en_dir = config.active_en_path_for("serif")
        if en_dir is None or not en_dir.is_dir():
            raise FileNotFoundError(f"Active EN Serif directory not found: {en_dir}")

        out_cfg = config.outputs
        ensure_safe_subdirs(
            en_dir,
            (
                out_cfg.global_subdir,
                out_cfg.manual_subdir,
                out_cfg.recolor_subdir,
                out_cfg.refit_subdir,
                out_cfg.reimage_subdir,
            ),
        )
        guard = ProtectedFolderGuard(
            en_dir,
            global_subdir=out_cfg.global_subdir,
            manual_subdir=out_cfg.manual_subdir,
            readonly_fallback_subdirs=("Crunchyroll",),
        )
        pre_snapshots = guard.capture_protected_snapshots()

        resolved = self._resolve_inputs(config, allow_network=allow_network)
        work_dir = config.work_path_for("serif")
        jp_root = resolved["jp_dir"]
        assert jp_root is not None
        jp_paths = {p.name.casefold(): p for p in discover_jp_textures(jp_root, CHARA_SERIF_RE)}
        rows = read_manifest(work_dir / "reports/manifest.csv")
        active, excluded, _ = scan_en_serif_tree(
            en_root=en_dir,
            global_subdir=out_cfg.global_subdir,
            manual_subdir=out_cfg.manual_subdir,
            recolor_subdir=out_cfg.recolor_subdir,
            refit_subdir=out_cfg.refit_subdir,
            reimage_subdir=out_cfg.reimage_subdir,
            excluded_release_dirs=config.options.excluded_release_dirs,
            include_excluded=config.options.include_excluded_dirs,
        )
        claimed = {key for key, assets in active.items() if any(a.provenance in ORGANIZED for a in assets)}
        result = PromoteResult()
        pending = []
        current_text = SerifTextResolver(overrides_path=config.serif_overrides_path,
                                         dictionary_path=resolved["serif_dict"],
                                         character_text_dir=resolved["char_text_dir"])
        for row in rows:
            if not row["output_path"]:
                continue
            path = Path(row["output_path"])
            if _selected and path != _selected:
                continue
            if not path.is_file():
                result.skipped.append((path, "Missing or rejected stage"))
                continue
            if str(row.get("limit_exceeded", "")).strip().lower() in {"true", "1", "yes"} and not include_over_limit:
                result.skipped.append((path, "OVER_LIMIT_PROPOSAL held from automatic bulk promotion"))
                continue
            parsed = parse_serif_filename(path.name)
            if parsed is None:
                raise ValueError(f"Invalid Serif filename: {path}")
            key = parsed[0], format_variant_key(parsed[1])
            correction = current_text.resolve(*key)
            if (key in current_text.override_entries and
                    (not correction.resolved or not row.get("draft_rendered", "").lower() == "true"
                     or " ".join(correction.en_text.split()) != row["target_text_en"])):
                raise RuntimeError(f"Serif override changed or requires correction. Rerun before promotion: {path.name}")
            if key in claimed or key in excluded:
                result.skipped.append((path, "Organized or excluded Serif variant already exists"))
                continue
            exact = row["bucket"] == BUCKET_EXACT_MATCH
            is_draft = row.get("draft_rendered", "").strip().lower() in {"true", "1", "yes"}
            if exact:
                requested = from_exact_dir
                subdir = out_cfg.global_subdir
                promoted = result.promoted_global
            elif is_draft:
                requested = from_draft_dir
                subdir = out_cfg.reimage_subdir
                promoted = result.promoted_reimage
            else:
                requested = from_refit_dir
                subdir = out_cfg.refit_subdir
                promoted = result.promoted_refit
            if requested and not path.resolve().is_relative_to(requested.resolve()):
                continue
            jp = jp_paths[path.name.casefold()]
            verify_serif_output(
                row,
                work_dir,
                read_png_dimensions(jp),
                tuple(p for p in (en_dir, config.global_serif_reference_path) if p),
                active_en_dir=en_dir,
                manual_subdir=out_cfg.manual_subdir,
            )
            dest = en_dir / subdir / path.parent.name / path.name
            guard.assert_promote_writable(dest, allow_global_add_only=exact)
            if dest.exists():
                result.skipped.append((path, "Destination already exists"))
                continue
            claimed.add(key)
            promoted.append((path, dest))
            pending.append((path, dest))

        # Finish validating every eligible file before the first active-tree write.
        if apply_changes:
            for path, dest in pending:
                dest.parent.mkdir(parents=True, exist_ok=True)
                with path.open("rb") as source, dest.open("xb") as output:
                    shutil.copyfileobj(source, output)
                if move_files:
                    path.unlink()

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
        """Apply the same manifest and collision checks as bulk promotion."""
        if not decision.output_path or not decision.output_path.is_file():
            raise FileNotFoundError(f"No staged output for {decision.filename}")
        result = self.promote(
            config, apply_changes=True, move_files=move_file,
            include_over_limit=True, _selected=decision.output_path,
        )
        for _, dest in result.promoted_global + result.promoted_refit + result.promoted_reimage:
            return dest
        raise ValueError(f"Stale, excluded or already installed Serif: {decision.filename}")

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
            reference_root=config.global_serif_reference_path,
        )
