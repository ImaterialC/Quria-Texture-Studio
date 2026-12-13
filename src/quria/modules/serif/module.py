"""SerifTextureModule scaffold — ready to clone the Name pipeline for catchphrase textures."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Optional

from quria.core.config import PreflightItem, PreflightReport, QuriaConfig, run_preflight
from quria.core.database import detect_db_schema, open_sqlite_readonly
from quria.core.plugin import PromoteResult, RunResult, TextureModule


CHARA_SERIF_RE = re.compile(r"^chara_serif_(\d+)(?:_(\d+))?\.png$", re.IGNORECASE)


class SerifTextureModule(TextureModule):
    """Plugin scaffold for `chara_serif_<unit_id>[_<nn>].png` catchphrase textures."""

    module_id = "serif"
    display_name = "Serif (Catchphrase Textures)"
    description = (
        "Scaffold ready for cloning the Name pipeline to localize chara_serif_*.png "
        "character catchphrase graphics using unit_profile.catch_copy."
    )
    is_implemented = False
    status_label = "READY_FOR_CLONING"
    filename_pattern = r"^chara_serif_(\d+)(?:_(\d+))?\.png$"

    @staticmethod
    def parse_serif_filename(filename: str) -> Optional[tuple[int, Optional[int]]]:
        """Parse (unit_id, variant_index) from chara_serif_<unit_id>[_<nn>].png."""
        match = CHARA_SERIF_RE.match(filename)
        if not match:
            return None
        unit_id = int(match.group(1))
        variant = int(match.group(2)) if match.group(2) is not None else None
        return unit_id, variant

    @staticmethod
    def roadmap_items() -> list[str]:
        return [
            "1. Re-use quria.core (config, CDN fetcher, schema-adaptive DB, ProtectedFolderGuard, Base64 gallery).",
            "2. Index active EN chara_serif_*.png across Global/, Manual/, Re_Color/, and Re_Image/.",
            "3. Map unit_id -> unit_profile.catch_copy & translated serif text dictionary.",
            "4. Add multi-line/vertical-to-horizontal catchphrase layout renderer in modules/serif/layout.py.",
            "5. Wire Serif QA checks (dialogue clipping, variant index parity _01.._05) into validator.",
        ]

    def preflight(self, config: QuriaConfig) -> PreflightReport:
        base_report = run_preflight(config, module_id="serif")
        items = list(base_report.items)

        # Probe unit_profile.catch_copy availability if local master.db exists
        local_db = config.sources.master_db.resolved_local_path(config.base_dir)
        if local_db is not None and local_db.is_file():
            try:
                conn = open_sqlite_readonly(local_db)
                try:
                    schema = detect_db_schema(conn)
                    if schema.has_catch_copy:
                        items.append(
                            PreflightItem(
                                "serif_catch_copy",
                                "DB unit_profile.catch_copy",
                                "OK",
                                f"Column present ({schema.schema_kind})",
                                str(local_db),
                                required=False,
                            )
                        )
                    else:
                        items.append(
                            PreflightItem(
                                "serif_catch_copy",
                                "DB unit_profile.catch_copy",
                                "WARNING",
                                "catch_copy column not present in unit_profile",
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
                "Serif Module Readiness",
                "WARNING",
                "Plugin interface ready; rendering/triage rules pending Serif rollout.",
                "",
                required=False,
            )
        )
        return PreflightReport(items=tuple(items))

    def _raise_roadmap(self, action: str) -> None:
        raise NotImplementedError(
            f"Serif module '{action}' is scaffolded and ready for implementation. "
            "Use `--module name` for active Name localization, or see README.md 'Serif Roadmap'."
        )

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
        self._raise_roadmap("run")
        raise AssertionError("unreachable")

    def promote(
        self,
        config: QuriaConfig,
        *,
        apply_changes: bool = False,
        fan_out: bool = True,
        move_files: bool = False,
        from_exact_dir: Optional[Path] = None,
        from_recolor_dir: Optional[Path] = None,
        from_draft_dir: Optional[Path] = None,
        allow_network: bool = True,
    ) -> PromoteResult:
        self._raise_roadmap("promote")
        raise AssertionError("unreachable")

    def build_previews(
        self,
        config: QuriaConfig,
        *,
        embed_images: Optional[bool] = None,
        output_html: Optional[Path] = None,
        allow_network: bool = True,
    ) -> dict[str, Any]:
        self._raise_roadmap("preview")
        raise AssertionError("unreachable")

    def validate(self, config: QuriaConfig, *, check_git_clean: bool = True, allow_network: bool = True) -> Any:
        self._raise_roadmap("validate")
        raise AssertionError("unreachable")
