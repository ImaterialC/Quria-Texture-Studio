"""Movable path & CDN configuration schema, loader, and preflight validator."""

from __future__ import annotations

import importlib.resources as importlib_resources
import json
import os
import re
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path
from typing import Any, Optional

from quria.core.module_paths import (
    datamine_root,
    resolve_en_module,
    resolve_jp_module,
    translation_repo_root,
)
from quria.core.name_paths import NAME_RE, SERIF_RE, name_root_issue

PREFER_MODES = ("local_then_cdn", "cdn_then_local", "local_only", "cdn_only")
_SKIP_WALK_DIRS = frozenset({".git", "__pycache__", ".venv", "venv", "_work", "cache", "node_modules"})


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
    serif_reference_root: str = ""
    name_dictionary: SourceSpec = field(default_factory=SourceSpec)
    va_dictionary: SourceSpec = field(default_factory=SourceSpec)
    unit_names_fallback: SourceSpec = field(default_factory=SourceSpec)
    name_overrides: str = "name_overrides.json"
    font_path: str = ""
    serif_font_path: str = ""
    serif_dictionary: SourceSpec = field(default_factory=SourceSpec)
    character_text_dir: SourceSpec = field(default_factory=SourceSpec)
    serif_overrides: str = "serif_overrides.json"
    serif_qc_samples: str = ""
    caravan_db_path: str = ""
    caravan_font_path: str = ""


@dataclass
class OutputsConfig:
    """Movable active EN tree, provenance subdirs, and staging work directory."""

    active_en_dir: str = ""
    global_subdir: str = "Global"
    recolor_subdir: str = "Re_Color"
    refit_subdir: str = "Re_Fit"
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
class KyoukaSyncConfig:
    """External launcher settings. Source locations stay in SourcesConfig."""

    root: str = ""
    python: str = "py"
    python_args: list[str] = field(default_factory=lambda: ["-3.12"])

    @classmethod
    def parse(cls, raw: Any) -> KyoukaSyncConfig:
        if not isinstance(raw, dict):
            raise ValueError("kyouka_sync must be an object")
        root = raw.get("root", "")
        executable = raw.get("python", "py")
        if not isinstance(root, str) or not isinstance(executable, str) or not executable.strip():
            raise ValueError("Invalid kyouka_sync root or python")
        args = raw.get("python_args", ["-3.12"] if executable == "py" else [])
        if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
            raise ValueError("kyouka_sync.python_args must be a list of strings")
        return cls(root, executable, args.copy())


@dataclass
class GitHubTLConfig:
    """Portable GitHub locations only. Credentials are resolved at upload time."""

    enabled: bool = False
    repo: str = "ImaterialC/A"
    branch: str = "main"
    path_prefix: str = "Quria/SerifTL"
    glossary_repo: str = "ImaterialC/PriconneRe-TL"
    glossary_path: str = "docs/glossary/glossary.json"

    @classmethod
    def parse(cls, raw: Any) -> GitHubTLConfig:
        if not isinstance(raw, dict):
            raise ValueError("github_tl must be an object")
        cfg = cls(**{f.name: raw[f.name] for f in fields(cls) if f.name in raw})
        cfg.validate()
        return cfg

    def validate(self) -> None:
        if not isinstance(self.enabled, bool):
            raise ValueError("github_tl.enabled must be a boolean")
        for key in ("repo", "glossary_repo"):
            value = getattr(self, key)
            pattern = r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+"
            if not isinstance(value, str) or not re.fullmatch(pattern, value) or value.split("/")[1] in {".", ".."}:
                raise ValueError(f"github_tl.{key} must be owner/name")
        for key in ("branch", "path_prefix", "glossary_path"):
            value = getattr(self, key)
            if not isinstance(value, str) or any(
                not re.fullmatch(r"[A-Za-z0-9_.-]+", part) or part in {".", ".."}
                for part in value.split("/")
            ):
                raise ValueError(f"Invalid github_tl.{key}. Use clean slash-separated components.")
        if (self.branch.startswith("-") or ".." in self.branch or self.branch == "HEAD"
                or any(p.startswith(".") or p.endswith((".", ".lock")) for p in self.branch.split("/"))):
            raise ValueError("Invalid github_tl.branch")


@dataclass
class SerifOcrConfig:
    """Optional local Manga OCR interpreter, resolved relative to config.json."""

    engine: str = "auto"
    python: str = ""
    python_args: list[str] = field(default_factory=list)

    @classmethod
    def parse(cls, raw: Any) -> SerifOcrConfig:
        if not isinstance(raw, dict):
            raise ValueError("ocr must be an object")
        engine = raw.get("engine", "auto")
        if engine not in ("auto", "manga_ocr"):
            raise ValueError("ocr.engine must be auto or manga_ocr")
        python = raw.get("python", "")
        args = raw.get("python_args", [])
        if not isinstance(python, str) or not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            raise ValueError("ocr.python must be a string and ocr.python_args a list of strings")
        return cls(engine, python.strip(), args.copy())


@dataclass
class QuriaConfig:
    """Top-level Quria Texture Studio configuration."""

    schema_version: int = 1
    active_module: str = "name"
    sources: SourcesConfig = field(default_factory=SourcesConfig)
    outputs: OutputsConfig = field(default_factory=OutputsConfig)
    options: PipelineOptions = field(default_factory=PipelineOptions)
    config_path: Path | None = field(default=None, repr=False, compare=False)

    kyouka_sync: KyoukaSyncConfig = field(default_factory=KyoukaSyncConfig)
    ocr: SerifOcrConfig = field(default_factory=SerifOcrConfig)
    github_tl: GitHubTLConfig = field(default_factory=GitHubTLConfig)

    @property
    def serif_dictionary_path(self) -> Path | None:
        spec = self.sources.serif_dictionary
        if spec.local_path.strip() or spec.cdn_url.strip():
            return spec.resolved_local_path(self.base_dir)
        return (self.work_path_for("serif") / "serif_dictionary.csv").resolve()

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
        # Do not treat a Serif-only reference archive (e.g. reference/crunchyroll/)
        # as an external Name datamine root.
        is_serif_only = (
            root.name.casefold() == "serif"
            or (root / "serif").is_dir()
            or (
                root.is_dir()
                and any(p.is_file() and SERIF_RE.fullmatch(p.name) for p in root.iterdir())
                and not any(p.is_file() and NAME_RE.fullmatch(p.name) for p in root.rglob("*"))
            )
        )
        if is_serif_only:
            return None
        return root

    @staticmethod
    def _resolve_serif_reference_dir(root: Optional[Path]) -> Optional[Path]:
        if root is None:
            return None
        for sub in ("serif", "a/unit/serif"):
            if (root / sub).is_dir():
                return root / sub
        if root.name.casefold() == "serif" or (
            root.is_dir() and any(p.is_file() and SERIF_RE.fullmatch(p.name) for p in root.iterdir())
        ):
            return root
        return root / "serif"

    @property
    def global_serif_reference_path(self) -> Optional[Path]:
        explicit = self.resolve_path(self.sources.serif_reference_root)
        if explicit is not None:
            return self._resolve_serif_reference_dir(explicit)
        return self._resolve_serif_reference_dir(self.resolve_path(self.sources.global_datamine_root))

    @property
    def has_crunchyroll_serif_reference(self) -> bool:
        """True when active Serif EN root contains a read-only Crunchyroll/ folder with Serif PNGs."""
        en_dir = self.active_en_path_for("serif")
        if en_dir is None or not en_dir.is_dir():
            return False
        crunchy_dir = en_dir / "Crunchyroll"
        if not crunchy_dir.is_dir():
            return False
        return any(p.is_file() and SERIF_RE.fullmatch(p.name) for p in crunchy_dir.rglob("*.png"))

    def reference_audit_for(self, module_id: Optional[str] = None) -> bool:
        """Return whether Reference Audit mode is active for the specified module."""
        if (module_id or self.active_module or "").strip().lower() == "caravan":
            return False
        mode = (self.options.reference_mode or "auto").strip().lower()
        if mode == "reference":
            return True
        if mode == "incremental":
            return False
        mod = (module_id or self.active_module or "name").strip().lower()
        if mod == "serif":
            ext_root = self.global_serif_reference_path
            has_ext_serif = bool(
                ext_root is not None
                and ext_root.is_dir()
                and any(p.is_file() and SERIF_RE.fullmatch(p.name) for p in ext_root.rglob("*.png"))
            )
            return (
                bool(self.sources.serif_reference_root.strip())
                or has_ext_serif
                or self.has_crunchyroll_serif_reference
            )
        return self.global_name_reference_path is not None

    @property
    def reference_audit(self) -> bool:
        return self.reference_audit_for(self.active_module)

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
        # Preserve the existing Name staging path; Serif and Caravan have distinct siblings.
        name_work = self.resolve_path(self.outputs.work_dir) or (self.base_dir / "_work/quria_name").resolve()
        module = module_id.strip().lower()
        if module in {"serif", "caravan"}:
            leaf = f"quria_{module}" if name_work.name.casefold() == "quria_name" else f"{name_work.name}_{module}"
            return (name_work.parent / leaf).resolve()
        return name_work

    @property
    def name_overrides_path(self) -> Optional[Path]:
        return self.resolve_path(self.sources.name_overrides)

    @property
    def serif_overrides_path(self) -> Optional[Path]:
        return self.resolve_path(self.sources.serif_overrides)

    @property
    def font_file_path(self) -> Optional[Path]:
        return self.resolve_path(self.sources.font_path)

    @property
    def serif_font_file_path(self) -> Optional[Path]:
        explicit = self.resolve_path(self.sources.serif_font_path)
        return explicit if explicit is not None else self.font_file_path

    @property
    def serif_qc_samples_path(self) -> Optional[Path]:
        return self.resolve_path(self.sources.serif_qc_samples)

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
        serif_reference_root=str(src_raw.get("serif_reference_root", "") or ""),
        name_dictionary=_parse_source_spec(src_raw.get("name_dictionary")),
        va_dictionary=_parse_source_spec(src_raw.get("va_dictionary")),
        unit_names_fallback=_parse_source_spec(src_raw.get("unit_names_fallback")),
        name_overrides=str(src_raw.get("name_overrides", "name_overrides.json") or ""),
        font_path=str(src_raw.get("font_path", "") or ""),
        serif_font_path=str(src_raw.get("serif_font_path", "") or ""),
        serif_dictionary=_parse_source_spec(src_raw.get("serif_dictionary")),
        character_text_dir=_parse_source_spec(src_raw.get("character_text_dir")),
        serif_overrides=str(src_raw.get("serif_overrides", "serif_overrides.json") or ""),
        caravan_db_path=str(src_raw.get("caravan_db_path") or ""),
        caravan_font_path=str(src_raw.get("caravan_font_path") or ""),
        serif_qc_samples=str(src_raw.get("serif_qc_samples", "") or ""),
    )

    outputs = OutputsConfig(
        active_en_dir=str(out_raw.get("active_en_dir", "") or ""),
        global_subdir=str(out_raw.get("global_subdir", "Global") or "Global"),
        recolor_subdir=str(out_raw.get("recolor_subdir", "Re_Color") or "Re_Color"),
        refit_subdir=str(out_raw.get("refit_subdir", "Re_Fit") or "Re_Fit"),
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
        github_tl=GitHubTLConfig.parse(data.get("github_tl", {})),
        ocr=SerifOcrConfig.parse(data.get("ocr", {})),
        kyouka_sync=KyoukaSyncConfig.parse(data.get("kyouka_sync", {})),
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


def config_to_dict(config: QuriaConfig) -> dict[str, Any]:
    config.github_tl.validate()
    return config.to_dict()


def save_config(config: QuriaConfig, path: Path) -> Path:
    """Persist QuriaConfig as formatted JSON."""
    target = path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(config_to_dict(config), indent=2, ensure_ascii=False) + "\n",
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


def discover_jp_textures(jp_dir: Path, pattern: re.Pattern[str]) -> list[Path]:
    """Recursively discover PNG files under `jp_dir` matching `pattern`.

    Handles both direct texture folders (e.g. `D:/CDN/a/unit/serif`) and parent CDN
    roots (e.g. `D:/CDN`), deduplicating deterministically by lowercase filename
    (preferring shallower relative depth, then lexicographical path order).
    """
    root = jp_dir.resolve()
    if not root.is_dir():
        return []

    found: dict[str, tuple[int, str, Path]] = {}
    for cur_dir, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d.casefold() not in _SKIP_WALK_DIRS)
        cur_path = Path(cur_dir)
        try:
            depth = len(cur_path.relative_to(root).parts)
        except ValueError:
            depth = 0
        for fname in sorted(filenames):
            if not pattern.match(fname):
                continue
            full_path = cur_path / fname
            key = fname.casefold()
            candidate = (depth, full_path.as_posix().casefold(), full_path)
            existing = found.get(key)
            if existing is None or candidate[:2] < existing[:2]:
                found[key] = candidate

    return [item[2] for item in sorted(found.values(), key=lambda x: x[2].name.casefold())]


def check_jp_texture_matches(
    jp_dir: Optional[Path],
    pattern: re.Pattern[str],
    module_label: str,
) -> Optional[PreflightItem]:
    """Check whether a local `jp_textures` directory contains files matching the active module."""
    if jp_dir is None or not jp_dir.is_dir():
        return None
    matched = discover_jp_textures(jp_dir, pattern)
    if matched:
        return PreflightItem(
            "jp_texture_matches",
            f"JP {module_label} PNGs",
            "OK",
            f"Found {len(matched)} matching PNG(s) under {jp_dir}",
            str(jp_dir),
            required=False,
        )
    return PreflightItem(
        "jp_texture_matches",
        f"JP {module_label} PNGs",
        "WARNING",
        (
            f"0 files matching {pattern.pattern} found under {jp_dir} (checked recursively). "
            "Verify jp_textures points to your CDN root or module texture folder."
        ),
        str(jp_dir),
        required=False,
    )


def run_preflight(config: QuriaConfig, *, module_id: Optional[str] = None) -> PreflightReport:
    """Validate all configured sources, outputs, and protected folders without crashing."""
    base_dir = config.base_dir
    module = module_id or config.active_module
    if module == "caravan":
        from quria.modules.caravan.sources import preflight
        return preflight(config)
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

    if module == "serif":
        root = config.global_serif_reference_path
        external = root and root.is_dir() and any(SERIF_RE.fullmatch(p.name) for p in root.rglob("*.png"))
        has_crunchy = config.has_crunchyroll_serif_reference
        fallback_note = (
            "Using read-only Crunchyroll/ then Global/ fallback per variant."
            if has_crunchy
            else "Using repository Global/ fallback per variant (no Crunchyroll/ or external Serif found)."
        )
        items.append(PreflightItem(
            "global_datamine_root", "Original Global Datamine", "OK" if external else "WARNING",
            f"External Serif: {root}. Fill missing variants from Crunchyroll/ (RO) then Global/."
            if external else fallback_note,
            str(root or ""), required=False,
        ))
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

    if module == "serif":
        s_font = config.resolve_path(config.sources.serif_font_path)
        if s_font is not None:
            if s_font.is_file():
                items.append(PreflightItem("serif_font_path", "Serif Font Override", "OK", f"Serif font ready ({s_font.name})", str(s_font), required=False))
            else:
                items.append(PreflightItem("serif_font_path", "Serif Font Override", "WARNING", f"Configured Serif font missing: {s_font}", str(s_font), required=False))
        qc_samples = config.serif_qc_samples_path
        if qc_samples is not None:
            if qc_samples.is_file():
                items.append(PreflightItem("serif_qc_samples", "Serif QC Samples", "OK", f"Loaded ({qc_samples.name})", str(qc_samples), required=False))
            else:
                items.append(PreflightItem("serif_qc_samples", "Serif QC Samples", "WARNING", f"File not found: {qc_samples}", str(qc_samples), required=False))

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
        crunchy_dir = en_dir / "Crunchyroll"
        global_count = sum(1 for _ in global_dir.rglob("*.png")) if global_dir.is_dir() else 0
        crunchy_count = sum(1 for _ in crunchy_dir.rglob("*.png")) if crunchy_dir.is_dir() else 0
        manual_count = sum(1 for _ in manual_dir.rglob("*.png")) if manual_dir.is_dir() else 0
        crunchy_note = f" + Crunchyroll/ RO ({crunchy_count} PNGs)" if crunchy_dir.is_dir() else ""
        items.append(
            PreflightItem(
                "global_guard",
                f"Protected {config.outputs.global_subdir}/",
                "PROTECTED",
                f"Read-only during run / Add-only during promote ({global_count} PNGs{crunchy_note})",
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
        if module == "serif":
            root_pngs = sum(1 for p in en_dir.iterdir() if p.is_file() and SERIF_RE.fullmatch(p.name))
            if crunchy_count > 0 or root_pngs > 0:
                notes = []
                if crunchy_count > 0:
                    notes.append(f"{crunchy_count} PNG(s) in legacy Crunchyroll/")
                if root_pngs > 0:
                    notes.append(f"{root_pngs} loose PNG(s) in Serif root")
                items.append(
                    PreflightItem(
                        "serif_legacy_layout",
                        "Serif Legacy / Duplicate Risk",
                        "WARNING",
                        (
                            f"Found {', '.join(notes)} inside active Alpha/Serif/. "
                            "Move fan-made root PNGs into Manual/ and relocate Crunchyroll/ outside src/ "
                            "(e.g. reference/crunchyroll/serif/) to avoid AlphaSwap duplicate shadowing."
                        ),
                        str(en_dir),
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
