"""Clean TextureModule plugin contract & registry ready for Serif cloning."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from quria.core.config import PreflightReport, QuriaConfig


BUCKET_EXISTING = "EXISTING"
BUCKET_EXACT_MATCH = "EXACT_MATCH"
BUCKET_NEEDS_RECOLOR = "NEEDS_RECOLOR"
BUCKET_MISSING_MASTER = "MISSING_MASTER"
BUCKET_UNMAPPED_TEXT = "UNMAPPED_TEXT"
BUCKET_SPECIAL_STYLE = "SPECIAL_STYLE_REVIEW"


@dataclass
class TriageDecision:
    """Processing result for a single datamined JP texture ID."""

    texture_id: int
    filename: str
    jp_path: Path
    jp_dimensions: str
    jp_palette: str
    jp_sha256: str
    unit_name: str
    unit_name_jp: str
    base_character: str
    folder_name: str
    rarity: Optional[int]
    target_style: str
    mapping_status: str
    profile_status: str
    bucket: str
    reason: str
    source_en_path: Optional[Path] = None
    source_en_style: str = ""
    source_en_voice_jp: str = ""
    output_path: Optional[Path] = None
    applied: bool = False
    recolored: bool = False
    draft_rendered: bool = False
    padded: bool = False
    padding_offset: str = ""
    voice_jp: str = ""
    voice_en: str = ""
    missing_master_path: Optional[Path] = None
    is_collab: bool = False
    is_duo: bool = False
    in_excluded_dir: bool = False
    name_source: str = ""
    unmapped_tokens: tuple[str, ...] = ()
    extra_notes: list[str] = field(default_factory=list)
    # Optional Serif-specific fields (unused / empty in Name module)
    unit_id: Optional[int] = None
    variant: str = ""
    variant_label: str = ""
    source_text_jp: str = ""
    target_text_en: str = ""
    text_source: str = ""
    active_en_path: Optional[Path] = None
    active_en_label: str = ""
    active_en_dimensions: str = ""
    reference_origin: str = ""
    reference_path: Optional[Path] = None
    reference_label: str = ""
    reference_dimensions: str = ""
    en_dimensions: str = ""
    dimension_action: str = ""
    ink_bbox: str = ""
    visible_ink_bbox: str = ""
    en_source_label: str = ""
    problem: str = ""
    proposal: str = ""
    source_sha256: str = ""
    scale_x: float = 1.0
    resize_scale: float = 1.0
    height_ratio: float = 1.0
    limit_exceeded: bool = False
    font_path: str = ""
    suspected_two_line: bool = False
    font_size: int = 0
    fallback_fonts: str = ""
    missing_glyphs: str = ""


@dataclass
class RunResult:
    """Standardized return object for TextureModule.run()."""

    module_id: str
    decisions: list[TriageDecision]
    reports: dict[str, Path]
    schema_kind: str
    unmapped_count: int = 0
    calibration_summary: str = ""


@dataclass
class PromoteResult:
    """Standardized return object for TextureModule.promote()."""

    promoted_global: list[tuple[Path, Path]] = field(default_factory=list)
    promoted_recolor: list[tuple[Path, Path]] = field(default_factory=list)
    promoted_refit: list[tuple[Path, Path]] = field(default_factory=list)
    promoted_reimage: list[tuple[Path, Path]] = field(default_factory=list)
    fanned_out: list[tuple[Path, Path]] = field(default_factory=list)
    skipped: list[tuple[Path, str]] = field(default_factory=list)
    promoted_caravan: list[tuple[Path, Path]] = field(default_factory=list)


class TextureModule(ABC):
    """Abstract base class implemented by texture pipelines (Name, Serif, etc.)."""

    module_id: str
    display_name: str
    description: str
    is_implemented: bool = False
    status_label: str = "READY"
    filename_pattern: str = ""

    @abstractmethod
    def preflight(self, config: QuriaConfig) -> PreflightReport:
        """Validate module-specific inputs and folders."""

    @abstractmethod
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
        """Execute triage, staging, recoloring, draft rendering, and reporting."""

    @abstractmethod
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
        """Promote approved staged assets into pure provenance folders."""

    @abstractmethod
    def build_previews(
        self,
        config: QuriaConfig,
        *,
        embed_images: Optional[bool] = None,
        output_html: Optional[Path] = None,
        allow_network: bool = True,
    ) -> dict[str, Any]:
        """Build/rebuild portable HTML gallery and PNG contact sheets."""

    @abstractmethod
    def validate(self, config: QuriaConfig, *, check_git_clean: bool = True, allow_network: bool = True) -> Any:
        """Run fail-fast QA verification."""


class ModuleRegistry:
    """Registry holding active and roadmap TextureModule plugins."""

    def __init__(self) -> None:
        self._modules: dict[str, TextureModule] = {}

    def register(self, module: TextureModule) -> None:
        self._modules[module.module_id.lower()] = module

    def get(self, module_id: str) -> TextureModule:
        key = (module_id or "").strip().lower()
        if key not in self._modules:
            available = ", ".join(sorted(self._modules))
            raise KeyError(f"Unknown texture module {module_id!r}. Available: {available}")
        return self._modules[key]

    def list_modules(self) -> list[TextureModule]:
        return list(self._modules.values())
