"""Headless CLI entry point for Quria: PriconneRe:TL Texture Studio (by Cornelia)."""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from collections import Counter
from collections.abc import Iterable
from contextlib import redirect_stdout
from dataclasses import asdict
from pathlib import Path
from typing import Optional

from quria import APP_BRANDING, __version__
from quria.core.config import QuriaConfig, SourceSpec, init_default_config, load_config
from quria.core.plugin import (
    BUCKET_EXACT_MATCH,
    BUCKET_EXISTING,
    BUCKET_MISSING_MASTER,
    BUCKET_NEEDS_RECOLOR,
    BUCKET_SPECIAL_STYLE,
    BUCKET_UNMAPPED_TEXT,
    TextureModule,
)
from quria.modules import CaravanTextureModule, create_default_registry


def _parse_id_list(values: Optional[Iterable[str]]) -> list[int]:
    result: list[int] = []
    if not values:
        return result
    for raw in values:
        for token in re.split(r"[\s,;]+", str(raw).strip()):
            if token:
                result.append(int(token))
    return result


def _apply_source_override(spec: SourceSpec, value: Optional[str]) -> None:
    if not value:
        return
    cleaned = value.strip()
    if cleaned.startswith(("http://", "https://")):
        spec.cdn_url = cleaned
        spec.prefer = "cdn_only"
    else:
        spec.local_path = cleaned
        spec.prefer = "local_then_cdn"


def _load_and_override_config(args: argparse.Namespace) -> QuriaConfig:
    cfg_path: Optional[Path] = getattr(args, "config", None)
    if cfg_path is not None:
        config = load_config(cfg_path)
    elif Path("config.json").is_file():
        config = load_config(Path("config.json"))
    else:
        config = QuriaConfig()

    if getattr(args, "module", None):
        config.active_module = args.module.strip().lower()

    _apply_source_override(config.sources.master_db, getattr(args, "master_db", None))
    _apply_source_override(config.sources.jp_textures, getattr(args, "jp_dir", None))
    if getattr(args, "global_datamine_root", None) is not None:
        config.sources.global_datamine_root = args.global_datamine_root
    if getattr(args, "serif_ref_root", None) is not None:
        config.sources.serif_reference_root = args.serif_ref_root
    if getattr(args, "reference_mode", None):
        config.options.reference_mode = args.reference_mode
    _apply_source_override(config.sources.name_dictionary, getattr(args, "name_dict", None))
    _apply_source_override(config.sources.va_dictionary, getattr(args, "va_dict", None))
    _apply_source_override(config.sources.unit_names_fallback, getattr(args, "unit_names", None))
    _apply_source_override(config.sources.serif_dictionary, getattr(args, "serif_dict", None))
    _apply_source_override(config.sources.character_text_dir, getattr(args, "char_text_dir", None))

    if getattr(args, "name_overrides", None):
        config.sources.name_overrides = str(args.name_overrides)
    if getattr(args, "serif_overrides", None):
        config.sources.serif_overrides = str(args.serif_overrides)
    if getattr(args, "font", None):
        config.sources.font_path = str(args.font)
    if getattr(args, "caravan_db", None):
        config.sources.caravan_db_path = args.caravan_db
    if getattr(args, "caravan_font", None):
        config.sources.caravan_font_path = args.caravan_font
    if getattr(args, "serif_font", None):
        config.sources.serif_font_path = str(args.serif_font)
    if getattr(args, "qc_samples", None):
        config.sources.serif_qc_samples = str(args.qc_samples)
    if getattr(args, "active_en_dir", None):
        config.outputs.active_en_dir = str(args.active_en_dir)
    if getattr(args, "work_dir", None):
        config.outputs.work_dir = str(args.work_dir)
    if getattr(args, "global_subdir", None):
        config.outputs.global_subdir = str(args.global_subdir)
    if getattr(args, "recolor_subdir", None):
        config.outputs.recolor_subdir = str(args.recolor_subdir)
    if getattr(args, "refit_subdir", None):
        config.outputs.refit_subdir = str(args.refit_subdir)
    if getattr(args, "reimage_subdir", None):
        config.outputs.reimage_subdir = str(args.reimage_subdir)
    if getattr(args, "manual_subdir", None):
        config.outputs.manual_subdir = str(args.manual_subdir)

    if getattr(args, "no_pad_canvas", False):
        config.options.pad_canvas = False
    if getattr(args, "strict_palette", False):
        config.options.strict_palette = True
    if getattr(args, "include_excluded", False):
        config.options.include_excluded_dirs = True
    if getattr(args, "exclude_draft_ids", None) is not None:
        config.options.excluded_draft_ids = _parse_id_list(args.exclude_draft_ids)

    embed_flag = getattr(args, "embed_images", None)
    if embed_flag is not None:
        config.options.embed_gallery_images = bool(embed_flag)

    config.normalize_shared_roots()
    return config


def _configure_safe_stdio() -> None:
    """Ensure stdout/stderr never crash on non-UTF-8 Windows codepages (e.g., cp932)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(errors="replace")
            except (AttributeError, ValueError, OSError):
                pass


def _safe_print(
    *values: object,
    file: Optional[object] = None,
    sep: str = " ",
    end: str = "\n",
) -> None:
    target = sys.stdout if file is None else file
    text = sep.join(str(v) for v in values)
    try:
        print(text, file=target, end=end)
    except UnicodeEncodeError:
        encoding = getattr(target, "encoding", None) or "ascii"
        sanitized = text.encode(encoding, errors="replace").decode(encoding, errors="replace")
        print(sanitized, file=target, end=end)


def build_cli_command(
    config: QuriaConfig,
    *,
    subcommand: str = "run",
    apply_stage: bool = False,
    recolor: bool = False,
    render_drafts: Optional[bool] = None,
    embed_images: Optional[bool] = None,
    qc_ids: str = "",
    qc_samples: Optional[str] = None,
    include_builtin_samples: bool = True,
    include_unpaired: bool = False,
    contact_sheets: bool = True,
) -> str:
    """Build an equivalent reproducible `quria` CLI command string (shared with GUI)."""
    parts = ["quria", subcommand]
    if config.config_path is not None:
        parts.extend(["--config", str(config.config_path)])
    if config.active_module and config.active_module != "name":
        parts.extend(["--module", config.active_module])

    is_serif = (config.active_module or "name").strip().lower() == "serif"
    if config.config_path is None:
        if config.sources.master_db.local_path:
            parts.extend(["--master-db", config.sources.master_db.local_path])
        elif config.sources.master_db.cdn_url:
            parts.extend(["--master-db", config.sources.master_db.cdn_url])
        if config.sources.jp_textures.local_path:
            parts.extend(["--jp-dir", config.sources.jp_textures.local_path])
        elif config.sources.jp_textures.cdn_url:
            parts.extend(["--jp-dir", config.sources.jp_textures.cdn_url])
        en_val = config.outputs.active_en_dir
        if en_val:
            parts.extend(["--active-en-dir", en_val])
        work_val = config.outputs.work_dir
        if work_val:
            parts.extend(["--work-dir", work_val])

    if config.active_module == "caravan":
        for flag, value in (
            ("--caravan-db", config.sources.caravan_db_path),
            ("--caravan-font", config.sources.caravan_font_path),
            ("--name-dict", config.sources.name_dictionary.local_path),
            ("--unit-names", config.sources.unit_names_fallback.local_path),
            ("--name-overrides", config.sources.name_overrides),
        ):
            if value:
                parts.extend([flag, value])
        if subcommand in {"run", "preview"}:
            embed = config.options.embed_gallery_images if embed_images is None else embed_images
            parts.append("--embed-images" if embed else "--no-embed-images")
        if subcommand == "run" and render_drafts is False:
            parts.append("--no-render-drafts")
        return " ".join(shlex.quote(p) for p in parts)

    if is_serif and config.sources.serif_font_path:
        parts.extend(["--serif-font", config.sources.serif_font_path])
    elif config.config_path is None and config.sources.font_path:
        parts.extend(["--font", config.sources.font_path])

    if config.sources.global_datamine_root:
        parts.extend(["--global-datamine-root", config.sources.global_datamine_root])
    if is_serif and config.sources.serif_reference_root:
        parts.extend(["--serif-ref-root", config.sources.serif_reference_root])
    if subcommand == "run":
        parts.extend(["--reference-mode", config.options.reference_mode])
        if apply_stage and not is_serif:
            parts.append("--apply")
        if recolor and not is_serif:
            parts.append("--recolor")
        if render_drafts is True:
            parts.append("--render-drafts")
        elif render_drafts is False:
            parts.append("--no-render-drafts")
        if not config.options.pad_canvas:
            parts.append("--no-pad-canvas")
        if not is_serif and config.options.strict_palette:
            parts.append("--strict-palette")
        effective_embed = config.options.embed_gallery_images if embed_images is None else embed_images
        parts.append("--embed-images" if effective_embed else "--no-embed-images")
    elif subcommand == "preview":
        effective_embed = config.options.embed_gallery_images if embed_images is None else embed_images
        parts.append("--embed-images" if effective_embed else "--no-embed-images")
    elif subcommand == "promote":
        if apply_stage:
            parts.append("--apply")
    elif subcommand == "qc":
        cleaned_ids = (qc_ids or "").strip()
        if cleaned_ids:
            parts.extend(["--ids", cleaned_ids])
        if is_serif:
            samples_val = (qc_samples or config.sources.serif_qc_samples or "").strip()
            if samples_val:
                parts.extend(["--qc-samples", samples_val])
            if not include_builtin_samples:
                parts.append("--no-builtin-samples")
            if include_unpaired:
                parts.append("--include-unpaired")
            if not contact_sheets:
                parts.append("--no-contact-sheets")
            effective_embed = False if embed_images is None else bool(embed_images)
            parts.append("--embed-images" if effective_embed else "--no-embed-images")
        else:
            effective_embed = True if embed_images is None else bool(embed_images)
            if not effective_embed:
                parts.append("--no-embed-images")

    return " ".join(shlex.quote(p) for p in parts)


def _add_common_source_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", type=Path, default=None, help="Path to config.json.")
    parser.add_argument("--module", type=str, default=None, help="Texture module to run (name | serif | caravan).")
    parser.add_argument("--caravan-db", help="Local JP unit_data database for Caravan only.")
    parser.add_argument("--caravan-font", help="Local bold TrueType/OpenType font for Caravan only.")
    parser.add_argument("--master-db", type=str, default=None, help="Override master.db local path or CDN URL.")
    parser.add_argument("--jp-dir", type=str, default=None, help="Shared datamine root (e.g. D:/CDN), legacy module folder or CDN zip URL.")
    parser.add_argument("--global-datamine-root", type=str, default=None, help="Read-only original Global EN datamine unit or Name folder; empty uses repository Global fallback.")
    parser.add_argument("--serif-ref-root", type=str, default=None, help="Optional read-only official Serif reference root (overrides global-datamine-root for Serif).")
    parser.add_argument("--reference-mode", choices=("auto", "reference", "incremental"), default=None, help="Auto audits existing IDs when Global source is configured; reference audits all; incremental skips installed IDs.")
    parser.add_argument("--active-en-dir", type=str, default=None, help="Translation repository root (e.g. D:/PriconneRe-TL), or legacy module folder.")
    parser.add_argument("--work-dir", type=str, default=None, help="Override staging & reports work folder.")
    parser.add_argument("--name-dict", type=str, default=None, help="Override 1_Names.txt local path or CDN URL.")
    parser.add_argument("--va-dict", type=str, default=None, help="Override 2_Voice Actress.txt local path or CDN URL.")
    parser.add_argument("--unit-names", type=str, default=None, help="Override unit_names.txt fallback path or CDN URL.")
    parser.add_argument("--name-overrides", type=str, default=None, help="Override name_overrides.json path.")
    parser.add_argument("--serif-dict", type=str, default=None, help="Override Serif dictionary (.csv/.tsv/.txt/.json) path or CDN URL.")
    parser.add_argument("--serif-overrides", type=str, default=None, help="Override serif_overrides.json path.")
    parser.add_argument("--char-text-dir", type=str, default=None, help="Override Text/Character/ directory path for Serif JP->EN lookup.")
    parser.add_argument("--font", type=str, default=None, help="Override TrueType/OpenType font path for draft rendering.")
    parser.add_argument("--serif-font", type=str, default=None, help="Override TrueType/OpenType font path specifically for Serif rendering.")
    parser.add_argument("--global-subdir", type=str, default=None, help="Override Global subdir name (default: Global).")
    parser.add_argument("--recolor-subdir", type=str, default=None, help="Override Re_Color subdir name (default: Re_Color).")
    parser.add_argument("--refit-subdir", type=str, default=None, help="Override Re_Fit subdir name (default: Re_Fit).")
    parser.add_argument("--reimage-subdir", type=str, default=None, help="Override Re_Image subdir name (default: Re_Image).")
    parser.add_argument("--manual-subdir", type=str, default=None, help="Override Manual subdir name (default: Manual).")
    parser.add_argument("--offline", action="store_true", help="Disable network CDN fetching (use local files/cache only).")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="quria",
        description=f"{APP_BRANDING} (v{__version__})",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    serif = sub.add_parser("serif", help="Work with Serif catchphrases.")
    serif_commands = serif.add_subparsers(dest="serif_command", required=True)
    ocr = serif_commands.add_parser("ocr", help="Transcribe missing JP from the latest Serif pipeline manifest.")
    ocr.add_argument("--config", type=Path, default=Path("config.json"))
    ocr.add_argument("--ids", action="append", help="Limit to comma-separated unit IDs, including their variants.")
    ocr.add_argument("--overwrite-jp", action="store_true", help="Refresh existing JP. Never replace English.")
    ocr.add_argument("--json", action="store_true", help="Emit a single JSON result.")
    export = serif_commands.add_parser("tl-export", help="Prepare a GitHub MCP translation request.")
    check = serif_commands.add_parser("tl-check", help="Preview new translations from GitHub.")
    sync = serif_commands.add_parser("tl-sync", help="Preview or apply GitHub or local translations.")
    for command in (export, check, sync):
        command.add_argument("--config", type=Path, default=Path("config.json"))
        command.add_argument("--json", action="store_true", help="Emit a single JSON result.")
    export.add_argument("--ids", action="append", help="Comma-separated unit IDs, including their variants.")
    export.add_argument("--push", action=argparse.BooleanOptionalAction, default=False,
                        help="Upload the input batch if credentials are available. Default: inline CSV.")
    sync.add_argument("--file", type=Path, help="Read a local translated CSV instead of GitHub.")
    sync.add_argument("--apply", action="store_true", help="Write validated translations to the dictionary.")
    sync.add_argument("--force", action="store_true", help="Allow replacing dictionary English on apply.")

    jp = sub.add_parser("jp", help="Check or update JP sources via Kyouka.")
    jp_commands = jp.add_subparsers(dest="jp_command", required=True)
    check = jp_commands.add_parser(
        "check", help="Read-only Master DB and JP texture check.",
        description="Set kyouka_sync.root in config.json. The default launcher is py -3.12.",
    )
    check.add_argument("--config", type=Path, help="Quria config file (default: config.json)")
    check.add_argument("--json", action="store_true", help="Emit a single JSON result.")

    sync = jp_commands.add_parser(
        "sync", help="Update the JP Master DB and fetch missing Name and Serif PNGs.",
        description="Close other Kyouka writers before updating JP sources.",
    )
    sync.add_argument("--config", type=Path, help="Quria config file (default: config.json)")
    sync.add_argument("--json", action="store_true", help="Emit a single JSON result.")
    sync.add_argument("--repair", type=Path, action="append", metavar="PNG",
                      help="Check this existing JP PNG and replace it only if corrupt. Repeatable.")

    # init-config
    init_p = sub.add_parser("init-config", help="Generate starter config.json and default name_overrides.json.")
    init_p.add_argument("--output", type=Path, default=Path("config.json"), help="Target config.json path.")
    init_p.add_argument("--overrides", type=Path, default=None, help="Target name_overrides.json path.")
    init_p.add_argument("--force", action="store_true", help="Overwrite existing config/overrides files.")

    # run
    run_p = sub.add_parser(
        "run",
        help="Run preflight, schema-adaptive triage, staging (Staged_Exact_Match / Needs_Review_Recolored / Draft_Rendered), and report generation.",
    )
    _add_common_source_flags(run_p)
    run_p.add_argument(
        "--apply",
        action="store_true",
        help="Stage verified EXACT_MATCH clones & padded canvases into work_dir/Staged_Exact_Match/ (never mutates Global/Manual/Re_Color/Re_Image).",
    )
    run_p.add_argument(
        "--recolor",
        action="store_true",
        help="Stage 2D LUT Pink <-> Golden recolors in work_dir/Needs_Review_Recolored/ (also enables drafts unless --no-render-drafts).",
    )
    run_p.add_argument("--render-drafts", action="store_true", help="Render Name, single-line Serif or Caravan drafts into work_dir/reports/Draft_Rendered/.")
    run_p.add_argument("--no-render-drafts", action="store_true", help="Disable draft rendering even when --recolor is passed.")
    run_p.add_argument("--no-pad-canvas", action="store_true", help="Disable 256x128 -> 512x128 transparent canvas padding.")
    run_p.add_argument("--strict-palette", action="store_true", help="Route JP palette/rarity mismatches to SPECIAL_STYLE_REVIEW.")
    run_p.add_argument("--include-excluded", action="store_true", help="Include release-excluded dirs as active EN templates.")
    run_p.add_argument("--exclude-draft-ids", action="append", default=None, help="Texture IDs excluded from draft rendering (default: 1185).")
    embed_grp = run_p.add_mutually_exclusive_group()
    embed_grp.add_argument("--embed-images", dest="embed_images", action="store_true", default=None, help="Embed Base64 PNGs inside gallery.html (default ON).")
    embed_grp.add_argument("--no-embed-images", dest="embed_images", action="store_false", help="Use lightweight relative image links with jp_ref/ copy.")

    # preview
    prev_p = sub.add_parser("preview", help="Build/rebuild portable gallery.html and PNG contact sheets from manifest.csv.")
    _add_common_source_flags(prev_p)
    prev_p.add_argument("--output-html", type=Path, default=None, help="Optional custom output path for gallery.html.")
    prev_embed = prev_p.add_mutually_exclusive_group()
    prev_embed.add_argument("--embed-images", dest="embed_images", action="store_true", default=True, help="Embed PNGs as Base64 data URIs (default ON).")
    prev_embed.add_argument("--no-embed-images", dest="embed_images", action="store_false", help="Write lightweight relative-path HTML + jp_ref/ copies.")

    # validate
    val_p = sub.add_parser("validate", help="Run fail-fast QA validation on active EN tree and staged outputs.")
    _add_common_source_flags(val_p)
    val_p.add_argument("--no-git-check", action="store_true", help="Skip git status check on protected folders.")

    # promote
    promo_p = sub.add_parser(
        "promote",
        help="Promote approved staged assets (Staged_Exact_Match->Global add-only, Recolor->Re_Color, Serif Review->Re_Fit, Drafts->Re_Image; Manual strictly read-only).",
    )
    _add_common_source_flags(promo_p)
    promo_p.add_argument("--ids", help="Reviewed Caravan unit IDs, comma-separated. Required for Caravan --apply.")
    promo_p.add_argument("--from-exact-dir", type=Path, default=None, help="Override Staged_Exact_Match directory.")
    promo_p.add_argument("--from-recolor-dir", type=Path, default=None, help="Override Needs_Review_Recolored directory.")
    promo_p.add_argument("--from-refit-dir", type=Path, default=None, help="Override Serif Squeezed_Review / Unwrapped_Review directory.")
    promo_p.add_argument("--from-draft-dir", type=Path, default=None, help="Override Draft_Rendered directory.")
    promo_p.add_argument("--apply", action="store_true", help="Execute file copies/moves (dry-run by default).")
    promo_p.add_argument("--no-fan-out", action="store_true", help="Do not clone promoted masters to matching alts.")
    promo_p.add_argument("--move", action="store_true", help="Move approved files out of staging instead of copying.")

    # qc: explicitly render existing official assets or synthetic probes for visual calibration
    qc_p = sub.add_parser(
        "qc", help="Generate independent official-vs-Quria Name/VA or Serif QC comparisons and HTML."
    )
    _add_common_source_flags(qc_p)
    qc_p.add_argument(
        "--ids",
        type=str,
        default="",
        help="Optional comma-separated IDs (Name: texture IDs; Serif: unit IDs, variant keys, or sample IDs).",
    )
    qc_p.add_argument(
        "--qc-samples",
        type=Path,
        default=None,
        help="Optional CSV/TSV/JSON Serif QC sample & reference-pairing file.",
    )
    qc_p.add_argument(
        "--no-builtin-samples",
        action="store_true",
        help="Disable built-in curated Serif QC calibration probes.",
    )
    qc_p.add_argument(
        "--include-unpaired",
        action="store_true",
        help="Include unpaired official Serif PNGs as UNMAPPED_TEXT rows in QC.",
    )
    qc_p.add_argument(
        "--no-contact-sheets",
        action="store_true",
        help="Skip generating 1:1 stacked checkerboard PNG contact sheets for Serif QC.",
    )
    qc_embed = qc_p.add_mutually_exclusive_group()
    qc_embed.add_argument(
        "--embed-images",
        dest="embed_images",
        action="store_true",
        default=None,
        help="Embed Base64 PNGs inside QC HTML (default ON for Name QC, OFF for Serif QC).",
    )
    qc_embed.add_argument(
        "--no-embed-images",
        dest="embed_images",
        action="store_false",
        help="Use relative PNG paths in QC HTML instead of Base64 images.",
    )

    # gui
    gui_p = sub.add_parser("gui", help="Launch the PySide6 desktop GUI studio.")
    gui_p.add_argument("--config", type=Path, default=None, help="Optional config.json to pre-load.")

    return parser


def _run_serif_ocr(args: argparse.Namespace) -> int:
    from quria.modules.serif.ocr import run_serif_ocr

    try:
        ids = set(_parse_id_list(args.ids)) if args.ids is not None else None
        if ids is not None and (not ids or min(ids) <= 0):
            raise ValueError("--ids requires positive unit IDs")
        with redirect_stdout(sys.stderr):
            result = run_serif_ocr(load_config(args.config), ids=ids, overwrite_jp=args.overwrite_jp)
    except Exception as exc:
        if args.json:
            _safe_print(json.dumps({"schema_version": 1, "error": str(exc)}))
        else:
            _safe_print(f"Serif OCR failed: {exc}", file=sys.stderr)
        return 1
    if args.json:
        _safe_print(json.dumps(asdict(result)))
    else:
        _safe_print(result.summary())
        for label, issues in (("Suspect", result.suspects), ("Failed", result.failures)):
            for name, reason in issues.items():
                _safe_print(f"{label} {name}: {reason}")
    return int(bool(result.failures))


def _run_serif_tl(args: argparse.Namespace) -> int:
    from quria.modules.serif.tl_sync import (
        TranslationRequest,
        check_github_serif_tl,
        export_serif_tl_batch,
        import_local_serif_csv,
        sync_github_serif_tl,
    )

    try:
        cfg = load_config(args.config)
        if args.serif_command == "tl-export":
            ids = set(_parse_id_list(args.ids)) if args.ids is not None else None
            if ids is not None and (not ids or min(ids) <= 0):
                raise ValueError("--ids requires positive unit IDs")
            result = export_serif_tl_batch(cfg, ids=ids, push=args.push)
        elif args.serif_command == "tl-check":
            result = check_github_serif_tl(cfg).result
        elif args.file is not None:
            result = import_local_serif_csv(cfg, args.file, apply=args.apply, force=args.force)
        else:
            result = sync_github_serif_tl(cfg, apply=args.apply, force=args.force)
    except Exception as exc:
        if args.json:
            _safe_print(json.dumps({"schema_version": 1, "error": str(exc)}))
        else:
            _safe_print(f"Serif translation failed: {exc}", file=sys.stderr)
        return 1
    dry_run = args.serif_command == "tl-sync" and not args.apply
    if args.json:
        _safe_print(json.dumps({"schema_version": 1, "dry_run": dry_run, **asdict(result)}))
    else:
        summary = ("Dry run • " if dry_run else "") + result.summary()
        if isinstance(result, TranslationRequest):
            text = f"{summary}\n{result.local_path}\n{result.prompt}" if result.prompt else summary
            # Redirected Windows stdout can default to a code page that loses JP and symbols.
            if hasattr(sys.stdout, "buffer") and not sys.stdout.isatty():
                sys.stdout.buffer.write((text + "\n").encode("utf-8"))
            else:
                _safe_print(text)
        else:
            _safe_print(summary)
            for reason in result.rejected_rows:
                _safe_print(reason)
    return int(not isinstance(result, TranslationRequest) and bool(result.rejected_rows))


def _run_jp(args: argparse.Namespace) -> int:
    from quria.core.jp_check import JPCheck, JPChecker
    from quria.core.jp_sync import JPSync, sync_jp

    sync = args.jp_command == "sync"

    try:
        config = _load_and_override_config(args)
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        result = (JPSync if sync else JPCheck)(warnings=[f"Configuration error: {exc}"])
    else:
        result = sync_jp(config, args.repair) if sync else JPChecker().check(config)

    if args.json:
        _safe_print(json.dumps({"schema_version": 1, **asdict(result)}))
    else:
        _safe_print(f"Master DB: {result.db_status}  Installed: {result.active_version or '?'}"
                    f"  Remote: {result.remote_version or '?'}")
        _safe_print(f"JP texture coverage: {result.coverage}")
        if isinstance(result, JPSync):
            _safe_print(f"Sync: {result.status}  Added: {len(result.added)}  Repaired: {len(result.repaired)}")
            for bundle, reason in result.failed.items():
                _safe_print(f"{bundle}: {reason}", file=sys.stderr)
        for family, missing in result.missing.items():
            _safe_print(f"{family.title()} missing: {len(missing)}")
            for name in missing:
                _safe_print(f"  {name}")
        for name in result.unresolved:
            _safe_print(f"Unresolved bundle: {name}")
        for warning in result.warnings:
            _safe_print(f"Warning: {warning}", file=sys.stderr)
    if isinstance(result, JPSync):
        return 130 if result.status == "cancelled" else int(result.status != "ok")
    return int(result.coverage == "unknown" or result.remote_version is None)


def main(argv: Optional[list[str]] = None) -> int:
    _configure_safe_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "serif":
        return _run_serif_ocr(args) if args.serif_command == "ocr" else _run_serif_tl(args)

    if args.command == "jp":
        return _run_jp(args)

    if args.command == "init-config":
        try:
            cfg_path, ovr_path = init_default_config(
                config_path=args.output,
                overrides_path=args.overrides,
                force=args.force,
            )
        except FileExistsError as err:
            _safe_print(f"[quria] {err}", file=sys.stderr)
            return 2
        _safe_print(f"[quria] Created config template : {cfg_path}")
        _safe_print(f"[quria] Created name overrides  : {ovr_path}")
        return 0

    if args.command == "gui":
        from quria.gui.main_window import launch_gui

        return launch_gui(config_path=args.config)

    registry = create_default_registry()
    try:
        config = _load_and_override_config(args)
        module = registry.get(config.active_module)
    except Exception as err:
        _safe_print(f"[quria] Configuration error: {err}", file=sys.stderr)
        return 2

    if isinstance(module, CaravanTextureModule):
        try:
            return _dispatch(args, config, module)
        except Exception as err:
            _safe_print(f"[quria] Caravan: {err}", file=sys.stderr)
            return 2
    return _dispatch(args, config, module)


def _dispatch(args: argparse.Namespace, config: QuriaConfig, module: TextureModule) -> int:
    allow_network = not getattr(args, "offline", False)

    if isinstance(module, CaravanTextureModule):
        for item in module.preflight(config).items:
            if item.status == "WARNING":
                _safe_print(f"[WARNING] {item.label}: {item.detail}")
    elif args.command == "promote" and args.ids is not None:
        _safe_print("[quria] promote --ids is only available for Caravan.", file=sys.stderr)
        return 2

    if args.command == "qc":
        if module.module_id == "name":
            try:
                from quria.modules.name.qc import build_name_qc

                raw_ids = (args.ids or "").strip()
                ids = {int(part.strip()) for part in raw_ids.split(",")} if raw_ids else None
                if ids is not None and (not ids or any(item <= 0 for item in ids)):
                    raise ValueError("--ids must contain positive numeric texture IDs")
                effective_embed = True if args.embed_images is None else bool(args.embed_images)
                res = build_name_qc(
                    config,
                    module._resolve_inputs(config, allow_network=allow_network, require_jp=False),
                    texture_ids=ids,
                    embed_images=effective_embed,
                )
            except (ValueError, FileNotFoundError, RuntimeError) as err:
                _safe_print(f"[quria] Name QC failed: {err}", file=sys.stderr)
                return 2
            _safe_print(f"[quria] Name QC: {res['rendered']}/{res['total']} candidates rendered")
            _safe_print(f"[quria] QC HTML: {res['gallery']}")
            _safe_print(f"[quria] QC manifest: {res['manifest']}")
            _safe_print("[quria] Active official assets unchanged; choices are proposals only.")
            return 0

        if module.module_id == "serif":
            try:
                from quria.modules.serif.qc import (
                    build_serif_qc,
                    parse_serif_qc_filters,
                )

                tokens = parse_serif_qc_filters(args.ids)
                effective_embed = False if args.embed_images is None else bool(args.embed_images)
                res = build_serif_qc(
                    config,
                    module._resolve_inputs(
                        config,
                        allow_network=allow_network,
                        require_jp=False,
                        require_db=False,
                    ),
                    qc_ids=tokens or None,
                    qc_samples_path=args.qc_samples,
                    include_builtin_samples=not args.no_builtin_samples,
                    include_unpaired=args.include_unpaired,
                    generate_contact_sheets=not args.no_contact_sheets,
                    embed_images=effective_embed,
                )
            except (ValueError, FileNotFoundError, RuntimeError) as err:
                _safe_print(f"[quria] Serif QC failed: {err}", file=sys.stderr)
                return 2
            _safe_print(f"[quria] Serif QC: {res['rendered']}/{res['total']} candidates rendered")
            _safe_print(f"[quria] Missing-glyph items : {res['missing_glyph_items']}")
            _safe_print(f"[quria] QC HTML             : {res['gallery']}")
            _safe_print(f"[quria] QC manifest         : {res['manifest']}")
            _safe_print(f"[quria] Contact sheets ({len(res['sheets'])}) : {res['sheets_dir']}")
            _safe_print(
                f"[quria] Unpaired template   : {res['template']} "
                f"({res['unpaired_official_count']} unpaired official PNGs)"
            )
            _safe_print("[quria] Active official assets unchanged; choices are proposals only.")
            return 0

        _safe_print(f"[quria] QC is not available for module '{module.module_id}'.", file=sys.stderr)
        return 2

    if args.command == "run":
        report = module.preflight(config)
        if not report.ok:
            _safe_print(f"[quria] Preflight check failed for module '{module.module_id}':", file=sys.stderr)
            for line in report.summary_lines():
                _safe_print(f"  {line}", file=sys.stderr)
            return 2

        if args.no_render_drafts:
            render_drafts_opt: Optional[bool] = False
        elif args.render_drafts:
            render_drafts_opt = True
        else:
            render_drafts_opt = None

        try:
            res = module.run(
                config,
                apply_stage=args.apply,
                recolor=args.recolor,
                render_drafts=render_drafts_opt,
                embed_images=args.embed_images,
                allow_network=allow_network,
            )
        except NotImplementedError as err:
            _safe_print(f"[quria] {err}", file=sys.stderr)
            return 3

        if isinstance(module, CaravanTextureModule):
            stats = Counter(d.mapping_status for d in res.decisions)
            _safe_print(f"[quria] Caravan: {len(res.decisions)} JP names | {dict(stats)}")
            for d in res.decisions:
                if d.mapping_status in {"CONFLICT", "UNMAPPED_JP_NAME", "SKIPPED"}:
                    _safe_print(f"{d.filename}: {d.reason}")
            _safe_print(f"Coverage: {res.reports['coverage_report']}")
            _safe_print(f"Preview: {res.reports['gallery']}")
            return 0
        counts = Counter(d.bucket for d in res.decisions)
        mode = "SERIF-RUN" if module.module_id == "serif" else ("STAGE-EXACT" if args.apply else "DRY-RUN")
        _safe_print(f"[quria] {APP_BRANDING} -- {module.display_name} ({mode})")
        _safe_print(f"  - DB Schema Detected   : {res.schema_kind}")
        _safe_print(f"  - Total JP Textures    : {len(res.decisions)}")
        if len(res.decisions) == 0 and res.calibration_summary:
            _safe_print(f"  ! {res.calibration_summary}")
        buckets_to_show = (
            (BUCKET_EXISTING, BUCKET_EXACT_MATCH, BUCKET_MISSING_MASTER, BUCKET_UNMAPPED_TEXT, BUCKET_SPECIAL_STYLE)
            if module.module_id == "serif"
            else (
                BUCKET_EXISTING,
                BUCKET_EXACT_MATCH,
                BUCKET_NEEDS_RECOLOR,
                BUCKET_MISSING_MASTER,
                BUCKET_SPECIAL_STYLE,
            )
        )
        for bucket in buckets_to_show:
            _safe_print(f"  - {bucket:22s}: {counts[bucket]}")
        if module.module_id == "serif":
            _safe_print(f"  - Dimension Audit      : {res.reports['dimension_audit']}")
            _safe_print(f"  - {res.calibration_summary}")
        if res.unmapped_count > 0:
            if module.module_id == "serif":
                _safe_print(
                    f"  ! WARNING: {res.unmapped_count} unmapped Serif line(s) detected -- "
                    f"fill {res.reports.get('unmapped_serifs')} or serif_overrides.json"
                )
            else:
                _safe_print(
                    f"  ! WARNING: {res.unmapped_count} unmapped JP character name(s) detected -- "
                    f"see {res.reports.get('unmapped_names')}"
                )
        _safe_print(f"  - Coverage Report      : {res.reports['coverage_report']}")
        _safe_print(f"  - Visual Gallery       : {res.reports['gallery']}")
        return 0

    if args.command == "preview":
        try:
            res = module.build_previews(
                config,
                embed_images=args.embed_images,
                output_html=args.output_html,
                allow_network=allow_network,
            )
        except NotImplementedError as err:
            _safe_print(f"[quria] {err}", file=sys.stderr)
            return 3
        if isinstance(module, CaravanTextureModule):
            _safe_print(f"[quria] Caravan preview: {res['gallery']}")
            return 0
        mode = "Base64 self-contained" if res["embed_images"] else f"Relative links ({res['jp_ref_copied']} jp_ref)"
        total_sheets = sum(len(v) for v in res.get("sheets", {}).values())
        _safe_print(f"[quria] Built gallery ({mode}): {res['gallery']}")
        _safe_print(f"[quria] Generated {total_sheets} PNG contact sheet(s).")
        return 0

    if args.command == "validate":
        try:
            summary = module.validate(
                config,
                check_git_clean=not args.no_git_check,
                allow_network=allow_network,
            )
        except NotImplementedError as err:
            _safe_print(f"[quria] {err}", file=sys.stderr)
            return 3
        if isinstance(module, CaravanTextureModule):
            _safe_print(f"[quria] Caravan validation passed: {summary.bucket_counts}")
            return 0
        _safe_print("[quria] QA validation passed:")
        _safe_print(f"  - Unique active filenames : {summary.unique_active_filenames}")
        _safe_print(f"  - VA-parity pairs checked : {summary.va_parity_checked}")
        _safe_print(f"  - Staged exact clones     : {summary.staged_exact_count} ({summary.staged_exact_padded} padded)")
        _safe_print(f"  - Staged recolors         : {summary.staged_recolor_count} ({summary.staged_recolor_padded} padded)")
        _safe_print(f"  - Missing-master copies   : {summary.missing_master_count}")
        _safe_print(f"  - Draft-rendered PNGs     : {summary.draft_rendered_count}")
        _safe_print(f"  - Unmapped JP guardrail   : {summary.unmapped_jp_count}")
        return 0

    if args.command == "promote":
        try:
            selection = {}
            if isinstance(module, CaravanTextureModule) and args.ids is not None:
                ids = [value.strip() for value in args.ids.split(",")]
                if not all(len(value) == 6 and value.isascii() and value.isdigit() for value in ids):
                    raise ValueError("Expected comma-separated six-digit Caravan unit IDs")
                selection["approved_ids"] = {int(value) for value in ids}
            res = module.promote(
                config,
                **selection,
                apply_changes=args.apply,
                fan_out=not args.no_fan_out,
                move_files=args.move,
                from_exact_dir=args.from_exact_dir,
                from_recolor_dir=args.from_recolor_dir,
                from_refit_dir=args.from_refit_dir,
                from_draft_dir=args.from_draft_dir,
                allow_network=allow_network,
            )
        except NotImplementedError as err:
            _safe_print(f"[quria] {err}", file=sys.stderr)
            return 3
        mode = "APPLY" if args.apply else "DRY-RUN"
        _safe_print(f"[quria] Promote ({mode}):")
        if isinstance(module, CaravanTextureModule):
            for _, target in res.promoted_caravan:
                _safe_print(f"  {target}")
            for path, reason in res.skipped:
                _safe_print(f"  Skipped {path.name}: {reason}")
            _safe_print(f"Caravan: {len(res.promoted_caravan)} | Skipped: {len(res.skipped)}")
            return 0
        _safe_print(f"  - Global/ (add-only)   : {len(res.promoted_global)}")
        _safe_print(f"  - Re_Color/            : {len(res.promoted_recolor)}")
        _safe_print(f"  - Re_Fit/              : {len(res.promoted_refit)}")
        _safe_print(f"  - Re_Image/            : {len(res.promoted_reimage)}")
        _safe_print(f"  - Alt fan-out          : {len(res.fanned_out)}")
        _safe_print(f"  - Skipped              : {len(res.skipped)}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
