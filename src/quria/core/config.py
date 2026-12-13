"""Movable path & CDN configuration schema, loader, and preflight validator."""

from __future__ import annotations

import importlib.resources as importlib_resources
import json
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Optional

from quria.core.name_paths import NAME_RE, SERIF_RE, name_root_issue
from quria.core.module_paths import datamine_root, translation_repo_root, resolve_en_module, resolve_jp_module


PREFER_MODES = ("local_then_cdn", "cdn_then_local", "local_only", "cdn_only")


@dataclass
class SourceSpec:
    """Configurable local path and/or CDN URL for a single input asset."""

    local_path: str = ""
    cdn_url: str = ""
    prefer: str = "local_then_cdn"

    def normalized_prefer(self) -> str:
        val = (self.prefer or "local_then_cdn").strip().lower()
        return val if val in PREFER_MODES else "local_then_cdn"

    def resolved_local_path(self, base_dir: Path) -> Optional[Path]:
        raw = (self.local_path or "").strip()
        if not raw:
            return None
        p = Path(raw).expanduser()
        return p.resolve() if p.is_absolute() else (base_dir / p).resolve()


@dataclass
class SourcesConfig:
    """All movable data and dictionary inputs."""

    master_db: SourceSpec = field(default_factory=SourceSpec)
    jp_textures: SourceSpec = field(default_factory=SourceSpec)
    global_datamine_root: str = ""
    name_dictionary: SourceSpec = field(default_factory=SourceSpec)
    va_dictionary: SourceSpec = field(default_factory=SourceSpec)
    unit_names_fallback: SourceSpec = field(default_factory=SourceSpec)
    name_overrides: str = "name_overrides.json"
    font_path: str = ""


@dataclass
class OutputsConfig:
    """Movable active EN tree, provenance subdirs, and staging work directory."""

    active_en_dir: str = ""
    global_subdir: str = "Global"
    recolor_subdir: str = "Re_Color"
    reimage_subdir: str = "Re_Image"
    manual_subdir: str = "Manual"
    work_dir: str = "_work/quria_name"


@dataclass
class PipelineOptions:
    """Behavioral pipeline defaults."""

    pad_canvas: bool = True
    strict_palette: bool = False
    reference_mode: str = "auto"  # auto | incremental | reference
    include_excluded_dirs: bool = False
    embed_gallery_images: bool = True
    excluded_draft_ids: list[int] = field(default_factory=lambda: [1185])
    excluded_release_dirs: list[str] = field(
        default_factory=lambda: ["New folder", "[Dump]", "Template"]
    )


@dataclass
class QuriaConfig:
    """Top-level Quria Texture Studio configuration."""

    schema_version: int = 1
    active_module: str = "name"
    sources: SourcesConfig = field(default_factory=SourcesConfig)
    outputs: OutputsConfig = field(default_factory=OutputsConfig)
    options: PipelineOptions = field(default_factory=PipelineOptions)
    config_path: Optional[Path] = field(default=None, repr=False, compare=False)

    @property
    def base_dir(self) -> Path:
        if self.config_path is not None:
            return self.config_path.resolve().parent
        return Path.cwd().resolve()

    def resolve_path(self, raw: str) -> Optional[Path]:
        cleaned = (raw or "").strip()
        if not cleaned:
            return None
        path = Path(cleaned).expanduser()
        return path.resolve() if path.is_absolute() else (self.base_dir / path).resolve()

    def normalize_shared_roots(self) -> None:
        """Migrate only recognized legacy canonical paths; do not write the config file."""
        for obj, attr, normalize in (
            (self.sources.jp_textures, "local_path", datamine_root),
            (self.outputs, "active_en_dir", translation_repo_root),
        ):
            raw = getattr(obj, attr)
            path = self.resolve_path(raw)
            if path is not None and normalize(path) != path:
                root = normalize(path)
                try:
                    relative = root.relative_to(self.base_dir).as_posix()
                except ValueError:
                    relative = str(root)
                setattr(obj, attr, relative if not Path(raw).is_absolute() else str(root))

    def jp_source_for(self, module_id: str) -> SourceSpec:
        spec = self.sources.jp_textures
        local = spec.resolved_local_path(self.base_dir)
        if local is None:
            return replace(spec)
        return replace(spec, local_path=str(resolve_jp_module(local, module_id)))

    @property
    def global_name_reference_path(self) -> Optional[Path]:
        """Resolve an original EN unit root or standalone Name folder."""
        root = self.resolve_path(self.sources.global_datamine_root)
        if root is None:
            return None
        if (root / "name").is_dir():
            return root / "name"
        if (root / "a" / "unit").is_dir():
            return root / "a" / "unit" / "name"
        return root

    @property
    def reference_audit(self) -> bool:
        mode = self.options.reference_mode
        return mode == "reference" or (mode == "auto" and bool(self.sources.global_datamine_root.strip()))

    @property
    def active_en_path(self) -> Optional[Path]:
        return self.active_en_path_for(self.active_module)

    def active_en_path_for(self, module_id: str) -> Optional[Path]:
        root = self.resolve_path(self.outputs.active_en_dir)
        return resolve_en_module(root, module_id).resolve() if root is not None else None

    @property
    def work_path(self) -> Path:
        return self.work_path_for(self.active_module)

    def work_path_for(self, module_id: str) -> Path:
        # Preserve the existing Name staging path; Serif always has a distinct sibling.
        name_work = self.resolve_path(self.outputs.work_dir) or (self.base_dir / "_work/quria_name").resolve()
        if module_id.strip().lower() == "serif":
            leaf = "quria_serif" if name_work.name.casefold() == "quria_name" else f"{name_work.name}_serif"
            return (name_work.parent / leaf).resolve()
        return name_work

    @property
    def name_overrides_path(self) -> Optional[Path]:
        return self.resolve_path(self.sources.name_overrides)

    @property
    def font_file_path(self) -> Optional[Path]:
        return self.resolve_path(self.sources.font_path)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload.pop("config_path", None)
        return payload


@dataclass(frozen=True)
class PreflightItem:
    """Single preflight diagnostic check result."""

    key: str
    label: str
    status: str  # OK, CDN_READY, WARNING, MISSING, PROTECTED
    detail: str
    path_or_url: str = ""
    required: bool = True


@dataclass(frozen=True)
class PreflightReport:
    """Structured preflight check result highlighting moved/missing paths cleanly."""

    items: tuple[PreflightItem, ...]

    @property
    def ok(self) -> bool:
        return all(
            item.status in {"OK", "CDN_READY", "PROTECTED", "WARNING"}
            for item in self.items
            if item.required
        )

    @property
    def missing_required(self) -> list[PreflightItem]:
        return [
            item
            for item in self.items
            if item.required and item.status == "MISSING"
        ]

    def summary_lines(self) -> list[str]:
        lines: list[str] = []
        for item in self.items:
            tag = f"[{item.status}]"
            lines.append(f"{tag:12s} {item.label}: {item.detail}")
        return lines


def _parse_source_spec(raw: Any) -> SourceSpec:
    if isinstance(raw, str):
        val = raw.strip()
        if val.startswith(("http://", "https://")):
            return SourceSpec(local_path="", cdn_url=val, prefer="cdn_only")
        return SourceSpec(local_path=val, cdn_url="", prefer="local_then_cdn")
    if isinstance(raw, dict):
        return SourceSpec(
            local_path=str(raw.get("local_path", "") or ""),
            cdn_url=str(raw.get("cdn_url", "") or ""),
            prefer=str(raw.get("prefer", "local_then_cdn") or "local_then_cdn"),
        )
    return SourceSpec()


def config_from_dict(data: dict[str, Any], config_path: Optional[Path] = None) -> QuriaConfig:
    """Construct a QuriaConfig from parsed JSON dictionary data."""
    src_raw = data.get("sources") or {}
    out_raw = data.get("outputs") or {}
    opt_raw = data.get("options") or {}

    sources = SourcesConfig(
        master_db=_parse_source_spec(src_raw.get("master_db")),
        jp_textures=_parse_source_spec(src_raw.get("jp_textures")),
        global_datamine_root=str(src_raw.get("global_datamine_root", "") or ""),
        name_dictionary=_parse_source_spec(src_raw.get("name_dictionary")),
        va_dictionary=_parse_source_spec(src_raw.get("va_dictionary")),
        unit_names_fallback=_parse_source_spec(src_raw.get("unit_names_fallback")),
        name_overrides=str(src_raw.get("name_overrides", "name_overrides.json") or ""),
        font_path=str(src_raw.get("font_path", "") or ""),
    )

    outputs = OutputsConfig(
        active_en_dir=str(out_raw.get("active_en_dir", "") or ""),
        global_subdir=str(out_raw.get("global_subdir", "Global") or "Global"),
        recolor_subdir=str(out_raw.get("recolor_subdir", "Re_Color") or "Re_Color"),
        reimage_subdir=str(out_raw.get("reimage_subdir", "Re_Image") or "Re_Image"),
        manual_subdir=str(out_raw.get("manual_subdir", "Manual") or "Manual"),
        work_dir=str(out_raw.get("work_dir", "_work/quria_name") or "_work/quria_name"),
    )

    raw_excl_ids = opt_raw.get("excluded_draft_ids", [1185])
    excl_ids = [int(x) for x in raw_excl_ids] if raw_excl_ids is not None else [1185]
    raw_excl_dirs = opt_raw.get("excluded_release_dirs", ["New folder", "[Dump]", "Template"])
    excl_dirs = [str(x) for x in raw_excl_dirs] if raw_excl_dirs is not None else ["New folder", "[Dump]", "Template"]

    options = PipelineOptions(
        pad_canvas=bool(opt_raw.get("pad_canvas", True)),
        strict_palette=bool(opt_raw.get("strict_palette", False)),
        reference_mode=str(opt_raw.get("reference_mode", "auto") or "auto"),
        include_excluded_dirs=bool(opt_raw.get("include_excluded_dirs", False)),
        embed_gallery_images=bool(opt_raw.get("embed_gallery_images", True)),
        excluded_draft_ids=excl_ids,
        excluded_release_dirs=excl_dirs,
    )

    config = QuriaConfig(
        schema_version=int(data.get("schema_version", 1)),
        active_module=str(data.get("active_module", "name") or "name").strip().lower(),
        sources=sources,
        outputs=outputs,
        options=options,
        config_path=config_path.resolve() if config_path is not None else None,
    )
    config.normalize_shared_roots()
    return config


def load_config(path: Optional[Path] = None) -> QuriaConfig:
    """Load config.json if present, or return an empty default QuriaConfig."""
    if path is None:
        return QuriaConfig()
    resolved = path.resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"Configuration file not found: {resolved}")
    payload = json.loads(resolved.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError(f"Configuration file must contain a JSON object: {resolved}")
    return config_from_dict(payload, config_path=resolved)


def save_config(config: QuriaConfig, path: Path) -> Path:
    """Persist QuriaConfig as formatted JSON."""
    target = path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(config.to_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    config.config_path = target
    return target


def read_packaged_default(filename: str) -> str:
    """Read a packaged JSON template from quria.defaults."""
    return (
        importlib_resources.files("quria.defaults")
        .joinpath(filename)
        .read_text(encoding="utf-8")
    )


def init_default_config(
    config_path: Path,
    overrides_path: Optional[Path] = None,
    force: bool = False,
) -> tuple[Path, Path]:
    """Write starter config.json and name_overrides.json without clobbering unless --force."""
    cfg_target = config_path.resolve()
    ovr_target = (
        overrides_path.resolve()
        if overrides_path is not None
        else (cfg_target.parent / "name_overrides.json").resolve()
    )

    if cfg_target.exists() and not force:
        raise FileExistsError(f"Config already exists (pass --force to overwrite): {cfg_target}")

    cfg_target.parent.mkdir(parents=True, exist_ok=True)
    default_cfg = json.loads(read_packaged_default("default_config.json"))
    try:
        rel_ovr = ovr_target.relative_to(cfg_target.parent).as_posix()
    except ValueError:
        rel_ovr = str(ovr_target)
    default_cfg["sources"]["name_overrides"] = rel_ovr
    cfg_target.write_text(
        json.dumps(default_cfg, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    if force or not ovr_target.exists():
        ovr_target.parent.mkdir(parents=True, exist_ok=True)
        ovr_target.write_text(
            read_packaged_default("default_name_overrides.json"),
            encoding="utf-8",
        )

    return cfg_target, ovr_target


def _check_source_item(
    key: str,
    label: str,
    spec: SourceSpec,
    base_dir: Path,
    expect_dir: bool,
    required: bool,
) -> PreflightItem:
    local = spec.resolved_local_path(base_dir)
    cdn = (spec.cdn_url or "").strip()
    prefer = spec.normalized_prefer()

    local_exists = False
    if local is not None:
        local_exists = local.is_dir() if expect_dir else local.is_file()

    if prefer in {"local_then_cdn", "local_only"} and local_exists:
        return PreflightItem(key, label, "OK", f"Local ready ({local})", str(local), required)

    if prefer == "cdn_then_local" and cdn:
        return PreflightItem(key, label, "CDN_READY", f"CDN configured ({cdn})", cdn, required)

    if local_exists:
        return PreflightItem(key, label, "OK", f"Local ready ({local})", str(local), required)

    if cdn and prefer != "local_only":
        return PreflightItem(key, label, "CDN_READY", f"Will fetch from CDN ({cdn})", cdn, required)

    if local is not None:
        detail = f"Moved or missing local {'folder' if expect_dir else 'file'}: {local}"
        return PreflightItem(
            key,
            label,
            "MISSING" if required else "WARNING",
            detail,
            str(local),
            required,
        )

    return PreflightItem(
        key,
        label,
        "MISSING" if required else "WARNING",
        "Not configured (set local_path or cdn_url in config.json).",
        "",
        required,
    )


def run_preflight(config: QuriaConfig, *, module_id: Optional[str] = None) -> PreflightReport:
    """Validate all configured sources, outputs, and protected folders without crashing."""
    base_dir = config.base_dir
    module = module_id or config.active_module
    jp_source = config.jp_source_for(module)
    items: list[PreflightItem] = [
        _check_source_item("master_db", "Master DB (SQLite)", config.sources.master_db, base_dir, expect_dir=False, required=True),
        _check_source_item("jp_textures", "JP Datamine Source", jp_source, base_dir, expect_dir=True, required=True),
        _check_source_item("name_dictionary", "Name Dictionary (1_Names.txt)", config.sources.name_dictionary, base_dir, expect_dir=False, required=False),
        _check_source_item("va_dictionary", "VA Dictionary (2_Voice Actress.txt)", config.sources.va_dictionary, base_dir, expect_dir=False, required=False),
        _check_source_item("unit_names_fallback", "Unit Names Fallback (unit_names.txt)", config.sources.unit_names_fallback, base_dir, expect_dir=False, required=False),
    ]

    if items[1].status == "OK":
        jp_root = Path(items[1].path_or_url)
        pattern = NAME_RE if module == "name" else SERIF_RE
        if not any(pattern.fullmatch(p.name) and p.is_file() for p in jp_root.rglob("*")):
            items[1] = PreflightItem(
                "jp_textures", "JP Datamine Source", "MISSING",
                f"No chara_{module}_*.png found in resolved module folder {jp_root}.",
                str(jp_root), required=True,
            )

    if module == "name":
        root = config.global_name_reference_path
        has_name = root is not None and root.is_dir() and any(
            p.is_file() and NAME_RE.fullmatch(p.name) for p in root.rglob("*")
        )
        items.append(PreflightItem(
            "global_datamine_root", "Original Global Datamine",
            "OK" if has_name else "WARNING",
            f"External original Name reference: {root}" if has_name else
            f"No external Name assets in {root or '(not configured)'}; using repository Global/ fallback "
            "(legacy Crunchyroll/ only if Global/ is empty).",
            str(root or ""), required=False,
        ))
    ovr = config.name_overrides_path
    if ovr is not None and ovr.is_file():
        items.append(PreflightItem("name_overrides", "Name Overrides JSON", "OK", f"Loaded ({ovr})", str(ovr), required=False))
    else:
        items.append(
            PreflightItem(
                "name_overrides",
                "Name Overrides JSON",
                "WARNING",
                f"Using built-in defaults (custom file not found: {ovr})" if ovr else "Using built-in defaults",
                str(ovr or ""),
                required=False,
            )
        )

    font = config.font_file_path
    if font is not None:
        if font.is_file():
            items.append(PreflightItem("font_path", "Draft Font Override", "OK", f"Font ready ({font.name})", str(font), required=False))
        else:
            items.append(PreflightItem("font_path", "Draft Font Override", "WARNING", f"Configured font missing: {font}", str(font), required=False))

    en_dir = config.active_en_path_for(module)
    if en_dir is None:
        items.append(
            PreflightItem(
                "active_en_dir",
                "Active EN Textures Dir",
                "MISSING",
                "Not configured (set outputs.active_en_dir in config.json).",
                "",
                required=True,
            )
        )
    elif not en_dir.is_dir():
        items.append(
            PreflightItem(
                "active_en_dir",
                "Active EN Textures Dir",
                "MISSING",
                f"Moved or missing folder: {en_dir}",
                str(en_dir),
                required=True,
            )
        )
    else:
        issue = name_root_issue(en_dir, (config.outputs.global_subdir, config.outputs.manual_subdir,
                                        config.outputs.recolor_subdir, config.outputs.reimage_subdir)) if module == "name" else ""
        items.append(PreflightItem("active_en_dir", "Active EN Textures Dir",
                                   "MISSING" if issue else "OK", issue or f"Ready ({en_dir})",
                                   str(en_dir), required=True))
        global_dir = en_dir / config.outputs.global_subdir
        manual_dir = en_dir / config.outputs.manual_subdir
        global_count = sum(1 for _ in global_dir.rglob("*.png")) if global_dir.is_dir() else 0
        manual_count = sum(1 for _ in manual_dir.rglob("*.png")) if manual_dir.is_dir() else 0
        items.append(
            PreflightItem(
                "global_guard",
                f"Protected {config.outputs.global_subdir}/",
                "PROTECTED",
                f"Read-only during run / Add-only during promote ({global_count} PNGs)",
                str(global_dir),
                required=False,
            )
        )
        items.append(
            PreflightItem(
                "manual_guard",
                f"Protected {config.outputs.manual_subdir}/",
                "PROTECTED",
                f"Strictly read-only across all operations ({manual_count} PNGs)",
                str(manual_dir),
                required=False,
            )
        )

    items.append(
        PreflightItem(
            "work_dir",
            "Staging & Reports Work Dir",
            "OK",
            f"Will write staging/reports to {config.work_path_for(module)}",
            str(config.work_path_for(module)),
            required=False,
        )
    )
    return PreflightReport(items=tuple(items))
