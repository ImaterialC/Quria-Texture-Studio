"""Local Caravan pipeline, review, and add-only promotion."""

from __future__ import annotations

from collections import Counter
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from PIL import Image

from quria.core.config import PreflightReport, QuriaConfig
from quria.core.plugin import (
    BUCKET_EXISTING, BUCKET_SPECIAL_STYLE, BUCKET_UNMAPPED_TEXT, PromoteResult,
    RunResult, TextureModule, TriageDecision,
)
from quria.core.validator import ValidationSummary, verify_protected_git_clean

from . import review, sources
from .render import SIZE, render
from .sources import Inputs, JP, manual_files, resolve


def _existing(manual: Path | None, dest: Path) -> str:
    if manual and dest.exists():
        return f"Manual conflict: {manual} | Generated: {dest}"
    if manual:
        return f"Manual: {manual}"
    return f"Already installed: {dest}" if dest.exists() else ""


def _scan(paths: Inputs, render_drafts: bool) -> list[TriageDecision]:
    manual = manual_files(paths.manual)
    names = paths.translations()
    decisions = []
    for jp in paths.inventory():
        key = JP.fullmatch(jp.name)[1]
        uid = int(key)
        dest = paths.output / jp.name
        reason = _existing(manual.get(key), dest)
        dec = TriageDecision(
            texture_id=uid, unit_id=uid, filename=jp.name, jp_path=jp,
            jp_dimensions="", jp_palette="", jp_sha256="", unit_name="", unit_name_jp="",
            base_character="", folder_name="Caravan", rarity=None, target_style="Caravan",
            mapping_status="MANUAL" if key in manual else "INSTALLED", profile_status="",
            bucket=BUCKET_EXISTING, reason=reason, source_en_path=manual.get(key),
            active_en_path=dest if dest.exists() else None,
        )
        decisions.append(dec)
        if reason:
            if dec.active_en_path and dec.source_en_path:
                dec.mapping_status = "CONFLICT"
            continue
        jp_name, english, source = names.get(uid, ("", "", "missing unit_id"))
        dec.unit_name_jp, dec.unit_name, dec.name_source = jp_name, english, source
        if not english:
            dec.bucket, dec.mapping_status = BUCKET_UNMAPPED_TEXT, "UNMAPPED_JP_NAME"
            dec.reason = f"No reliable English name for {uid} ({source})"
            continue
        dec.target_text_en = f"{english} appears!"
        dec.bucket, dec.mapping_status = BUCKET_SPECIAL_STYLE, "CANDIDATE"
        dec.reason = "Draft rendering disabled"
        if not render_drafts:
            continue
        try:
            data = jp.read_bytes()
            dec.jp_sha256 = sha256(data).hexdigest()
            with Image.open(BytesIO(data), formats=["PNG"]) as original:
                dec.jp_dimensions = f"{original.width}×{original.height}"
                draft = render(original, dec.target_text_en, paths.font)
            buffer = BytesIO()
            draft.save(buffer, "PNG")
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            dec.mapping_status, dec.reason = "SKIPPED", str(exc)
            continue
        dec.output_path = paths.drafts / jp.name
        review.save_work(dec.output_path, buffer.getvalue())
        dec.source_sha256 = sha256(buffer.getvalue()).hexdigest()
        dec.draft_rendered = True
        dec.bucket, dec.mapping_status = "DRAFT_RENDERED", "DRAFT"
        dec.reason = f"{source} · {paths.font.name}"
    return decisions


def _promote(paths: Inputs, rows: list[dict], apply: bool) -> PromoteResult:
    result = PromoteResult()
    names = paths.translations()
    for row in rows:
        filename = row["filename"]
        draft, dest = paths.drafts / filename, paths.output / filename
        uid = row["id"]
        manual = manual_files(paths.manual).get(f"{uid:06d}")
        reason = _existing(manual, dest)
        if reason:
            result.skipped.append((draft, reason))
            continue
        jp_name, english, _ = names.get(uid, ("", "", ""))
        if not english or jp_name != row["jp"] or row["text"] != f"{english} appears!":
            result.skipped.append((draft, "Name changed or unavailable. Run Pipeline again."))
            continue
        try:
            data = review.reviewed_bytes(paths, row)
            if apply:
                paths.output.mkdir(parents=True, exist_ok=True)
                with dest.open("xb") as stream:
                    stream.write(data)
        except (OSError, ValueError) as exc:
            result.skipped.append((draft, str(exc)))
            continue
        result.promoted_caravan.append((draft, dest))
    return result


class CaravanTextureModule(TextureModule):
    module_id = "caravan"
    display_name = "Caravan"
    description = "English buddy arrival banners from local JP textures"
    filename_pattern = JP.pattern
    is_implemented = True

    def preflight(self, config: QuriaConfig) -> PreflightReport:
        return sources.preflight(config)

    def run(self, config: QuriaConfig, *, apply_stage=False, recolor=False, render_drafts=None,
            embed_images=None, allow_network=True) -> RunResult:
        report = self.preflight(config)
        if not report.ok:
            raise ValueError("\n".join(report.summary_lines()))
        paths = resolve(config)
        decisions = _scan(paths, render_drafts is not False)
        coverage = review.save_inventory(paths, decisions)
        preview = self.build_previews(config, embed_images=embed_images)
        return RunResult(
            self.module_id, decisions, {"coverage_report": coverage, "gallery": preview["gallery"]},
            "unit_data.unit_id", sum(d.bucket == BUCKET_UNMAPPED_TEXT for d in decisions),
        )

    def build_previews(self, config: QuriaConfig, *, embed_images=None, output_html=None,
                       allow_network=True) -> dict:
        embed = config.options.embed_gallery_images if embed_images is None else embed_images
        return review.gallery(resolve(config), embed, output_html)

    def promote(self, config: QuriaConfig, *, apply_changes=False, fan_out=False, move_files=False,
                from_exact_dir=None, from_recolor_dir=None, from_refit_dir=None, from_draft_dir=None,
                allow_network=True, approved_ids: set[int] | None = None) -> PromoteResult:
        if move_files or any((from_exact_dir, from_recolor_dir, from_refit_dir, from_draft_dir)):
            raise ValueError("Caravan only copies reviewed drafts from the current run")
        if apply_changes and not approved_ids:
            raise ValueError("Choose reviewed Caravan IDs with --ids before --apply")
        paths = resolve(config)
        rows = [r for r in review.inventory(paths) if r["status"] == "DRAFT"]
        if approved_ids is not None:
            unknown = approved_ids.difference(r["id"] for r in rows)
            if unknown:
                raise ValueError(f"No current draft for {sorted(unknown)}")
            rows = [r for r in rows if r["id"] in approved_ids]
        return _promote(paths, rows, apply_changes)

    def approve_reviewed(self, config: QuriaConfig, selected: list[TriageDecision]) -> PromoteResult:
        paths = resolve(config)
        inventory = {row["filename"]: row for row in review.inventory(paths)}
        rows = []
        for decision in selected:
            row = inventory.get(decision.filename)
            if (not row or not decision.draft_rendered or row["status"] != "DRAFT"
                    or decision.output_path != paths.drafts / decision.filename
                    or decision.jp_path != paths.jp / decision.filename
                    or decision.target_text_en != row["text"]
                    or decision.source_sha256 != row["draft_sha256"]
                    or decision.jp_sha256 != row["jp_sha256"]):
                raise ValueError(f"Stale draft: {decision.filename}. Run Pipeline again.")
            rows.append(row)
        return _promote(paths, rows, True)

    def validate(self, config: QuriaConfig, *, check_git_clean=True, allow_network=True) -> ValidationSummary:
        paths = resolve(config)
        if check_git_clean:
            verify_protected_git_clean(paths.en, ("Texture/Caravan",))
        rows = review.inventory(paths)
        counts = Counter(r["status"] for r in rows)
        active = [p for p in paths.output.iterdir() if JP.fullmatch(p.name)] if paths.output.is_dir() else []
        for row in rows:
            if row["status"] == "DRAFT":
                review.reviewed_bytes(paths, row)
        for path in active + [paths.drafts / r["filename"] for r in rows if r["status"] == "DRAFT"]:
            with Image.open(path, formats=["PNG"]) as image:
                if image.size != SIZE or image.mode != "RGBA" or image.getextrema()[3] != (0, 255):
                    raise ValueError(f"Invalid Caravan canvas or transparency: {path}")
        return ValidationSummary(
            unique_active_filenames=len(active), va_parity_checked=0, staged_exact_count=0,
            staged_exact_padded=0, staged_recolor_count=0, staged_recolor_padded=0,
            missing_master_count=0, draft_rendered_count=counts["DRAFT"],
            unmapped_jp_count=counts["UNMAPPED_JP_NAME"], bucket_counts=dict(counts),
        )
