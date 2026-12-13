"""Fail-fast QA validator enforcing all Round 6A and provenance safety guarantees."""

from __future__ import annotations

import csv
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from PIL import Image

from quria.core.guards import ProtectedFolderGuard, sha256_file
from quria.core.name_paths import require_name_textures
from quria.core.name_resolver import contains_japanese_script, normalize_voice_jp


DEFAULT_HARD_EXCLUDED_DRAFT_IDS: frozenset[int] = frozenset({1185})


@dataclass(frozen=True)
class ValidationSummary:
    """Structured QA validation summary."""

    unique_active_filenames: int
    va_parity_checked: int
    staged_exact_count: int
    staged_exact_padded: int
    staged_recolor_count: int
    staged_recolor_padded: int
    missing_master_count: int
    draft_rendered_count: int
    unmapped_jp_count: int
    bucket_counts: dict[str, int]


def _is_truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"true", "1", "yes"}


def _parse_offset(value: str | None) -> tuple[int, int]:
    raw = (value or "").strip()
    parts = [p.strip() for p in raw.split(",")]
    if len(parts) != 2:
        raise RuntimeError(f"Invalid padding_offset format: {raw!r}")
    return int(parts[0]), int(parts[1])


def _dimensions(path: Path) -> tuple[int, int]:
    with Image.open(path) as img:
        return img.size


def _alpha_bytes(path: Path) -> bytes:
    with Image.open(path) as img:
        return img.convert("RGBA").getchannel("A").tobytes()


def verify_padded_image(
    output_path: Path,
    source_path: Path,
    expected_size: tuple[int, int],
    offset: tuple[int, int],
    exact_rgb_center: bool,
    label: str,
) -> None:
    """Verify padded canvas dimensions, center pixel/alpha parity, and strictly transparent borders."""
    dx, dy = offset
    with Image.open(output_path) as out_img, Image.open(source_path) as src_img:
        out_rgba = out_img.convert("RGBA")
        src_rgba = src_img.convert("RGBA")

    if out_rgba.size != expected_size:
        raise RuntimeError(f"Padded dimensions mismatch for {label}: expected {expected_size}, got {out_rgba.size}")

    src_w, src_h = src_rgba.size
    out_w, out_h = out_rgba.size
    if dx < 0 or dy < 0 or dx + src_w > out_w or dy + src_h > out_h:
        raise RuntimeError(f"Padding offset {offset} out of bounds for {label} ({src_rgba.size} -> {out_rgba.size})")

    center_crop = out_rgba.crop((dx, dy, dx + src_w, dy + src_h))
    if exact_rgb_center:
        if center_crop.tobytes() != src_rgba.tobytes():
            raise RuntimeError(f"Padded center RGBA pixels differ from untouched EN template: {label}")
    else:
        if center_crop.getchannel("A").tobytes() != src_rgba.getchannel("A").tobytes():
            raise RuntimeError(f"Padded recolored center alpha differs from source EN template: {label}")

    alpha_ch = out_rgba.getchannel("A")
    border_boxes = [
        (0, 0, dx, out_h),
        (dx + src_w, 0, out_w, out_h),
        (dx, 0, dx + src_w, dy),
        (dx, dy + src_h, dx + src_w, out_h),
    ]
    for box in border_boxes:
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        strip = alpha_ch.crop(box)
        _, hi = strip.getextrema()
        if hi != 0:
            raise RuntimeError(f"Non-transparent border pixel (max alpha={hi}) detected in padded canvas: {label}")


def read_manifest(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def verify_protected_git_clean(
    en_root: Path,
    protected_subdirs: Iterable[str] = ("Global", "Manual"),
) -> None:
    """If en_root resides in a Git worktree, fail if Global/ or Manual/ has uncommitted edits."""
    try:
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=en_root,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return
    if top.returncode != 0:
        return
    repo_root = Path(top.stdout.strip()).resolve()
    for sub in protected_subdirs:
        target = (en_root / sub).resolve()
        if not target.exists():
            continue
        try:
            rel = target.relative_to(repo_root).as_posix()
        except ValueError:
            continue
        res = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=all", "--", rel],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=True,
        )
        if res.stdout.strip():
            raise RuntimeError(f"Protected folder has uncommitted git changes: {rel}\n{res.stdout}")


def verify_unique_active_filenames(
    en_root: Path,
    excluded_dirs: Iterable[str] = ("New folder", "[Dump]", "Template"),
) -> int:
    """Fail if duplicate active chara_name PNG filenames exist across active provenance trees."""
    excluded_lower = {d.casefold() for d in excluded_dirs}
    by_name: dict[str, list[str]] = {}
    if not en_root.is_dir():
        return 0
    for path in en_root.rglob("*.png"):
        relative = path.relative_to(en_root)
        if any(part.casefold() in excluded_lower for part in relative.parts[:-1]):
            continue
        key = path.name.casefold()
        by_name.setdefault(key, []).append(relative.as_posix())

    duplicates = {name: paths for name, paths in by_name.items() if len(paths) > 1}
    if duplicates:
        details = "\n".join(f"  {name}: {', '.join(paths)}" for name, paths in sorted(duplicates.items()))
        raise RuntimeError(f"Duplicate active texture filenames detected:\n{details}")
    return len(by_name)


def verify_va_parity(rows: list[dict[str, str]]) -> int:
    """Fail if any EXACT_MATCH or NEEDS_RECOLOR pairs conflicting non-empty voice_jp values."""
    checked = 0
    mismatches: list[str] = []
    for row in rows:
        bucket = row.get("bucket", "")
        if bucket not in {"EXACT_MATCH", "NEEDS_RECOLOR"}:
            continue
        target_va = normalize_voice_jp(row.get("voice_jp") or "")
        source_va = normalize_voice_jp(row.get("source_en_voice_jp") or "")
        if target_va and source_va:
            checked += 1
            if target_va != source_va:
                mismatches.append(
                    f"  {row.get('filename', '')} ({bucket}, {row.get('unit_name', '')}): "
                    f"source_en_voice_jp={row.get('source_en_voice_jp', '')!r} != "
                    f"target voice_jp={row.get('voice_jp', '')!r} "
                    f"(source={row.get('source_en_path', '')})"
                )
    if mismatches:
        raise RuntimeError(
            "VA-parity mismatch detected between source EN template and target JP unit:\n"
            + "\n".join(mismatches)
        )
    return checked


def verify_staged_exact(
    work_dir: Path,
    jp_dir: Path,
    rows: list[dict[str, str]],
) -> tuple[int, int]:
    """Verify Staged_Exact_Match/ PNGs match JP dimensions and source EN template (or padded center)."""
    jp_sources = {path.name.casefold(): path for path in require_name_textures(jp_dir).values()}
    exact_root = (work_dir / "Staged_Exact_Match").resolve()
    exact_rows = [row for row in rows if row.get("bucket") == "EXACT_MATCH" and _is_truthy(row.get("applied"))]
    expected_paths: set[Path] = set()
    padded_count = 0

    for row in exact_rows:
        filename = row.get("filename", "")
        staged = Path(row.get("output_path", "")).resolve()
        source_en = Path(row.get("source_en_path", "")).resolve()
        jp = jp_sources.get(filename.casefold(), jp_dir / filename)
        if exact_root not in staged.parents:
            raise RuntimeError(f"Staged exact-match output is not under Staged_Exact_Match/: {staged}")
        if not staged.is_file() or not source_en.is_file() or not jp.is_file():
            raise RuntimeError(f"Missing exact-match verification input for {filename}.")

        jp_size = _dimensions(jp)
        if _dimensions(staged) != jp_size:
            raise RuntimeError(f"Staged exact dimensions differ from JP counterpart: {filename}")

        if _is_truthy(row.get("padded")):
            offset = _parse_offset(row.get("padding_offset"))
            verify_padded_image(
                output_path=staged,
                source_path=source_en,
                expected_size=jp_size,
                offset=offset,
                exact_rgb_center=True,
                label=filename,
            )
            padded_count += 1
        else:
            if sha256_file(staged) != sha256_file(source_en):
                raise RuntimeError(f"Staged exact SHA-256 differs from EN template: {filename}")

        expected_paths.add(staged)

    actual_paths = {p.resolve() for p in exact_root.rglob("*.png")} if exact_root.exists() else set()
    unexpected = actual_paths - expected_paths
    missing = expected_paths - actual_paths
    if unexpected:
        raise RuntimeError(
            "Staged_Exact_Match/ contains unreferenced PNGs: " + ", ".join(str(p) for p in sorted(unexpected))
        )
    if missing:
        raise RuntimeError(
            "Manifest exact clones are missing from Staged_Exact_Match/: " + ", ".join(str(p) for p in sorted(missing))
        )
    return len(actual_paths), padded_count


def verify_recolors(
    work_dir: Path,
    jp_dir: Path,
    rows: list[dict[str, str]],
) -> tuple[int, int]:
    """Verify staged Needs_Review_Recolored/ PNGs preserve alpha & dimensions."""
    jp_sources = {path.name.casefold(): path for path in require_name_textures(jp_dir).values()}
    recolor_root = (work_dir / "Needs_Review_Recolored").resolve()
    recolor_rows = [row for row in rows if row.get("bucket") == "NEEDS_RECOLOR" and _is_truthy(row.get("recolored"))]
    expected_paths: set[Path] = set()
    padded_count = 0

    for row in recolor_rows:
        filename = row.get("filename", "")
        staged = Path(row.get("output_path", "")).resolve()
        source_en = Path(row.get("source_en_path", "")).resolve()
        jp = jp_sources.get(filename.casefold(), jp_dir / filename)
        if recolor_root not in staged.parents:
            raise RuntimeError(f"Recolored output is not staged under Needs_Review_Recolored/: {staged}")
        if not staged.is_file() or not source_en.is_file() or not jp.is_file():
            raise RuntimeError(f"Missing staged recolor, EN source, or JP target for {filename}.")

        jp_size = _dimensions(jp)
        if _dimensions(staged) != jp_size:
            raise RuntimeError(f"Recolored dimensions differ from JP target: {filename}")

        if _is_truthy(row.get("padded")):
            offset = _parse_offset(row.get("padding_offset"))
            verify_padded_image(
                output_path=staged,
                source_path=source_en,
                expected_size=jp_size,
                offset=offset,
                exact_rgb_center=False,
                label=filename,
            )
            padded_count += 1
        else:
            if _dimensions(staged) != _dimensions(source_en):
                raise RuntimeError(f"Recolored dimensions differ from source EN template: {filename}")
            if _alpha_bytes(staged) != _alpha_bytes(source_en):
                raise RuntimeError(f"Recolored alpha channel differs from source EN template: {filename}")

        expected_paths.add(staged)

    actual_paths = {p.resolve() for p in recolor_root.rglob("*.png")} if recolor_root.exists() else set()
    unexpected = actual_paths - expected_paths
    missing = expected_paths - actual_paths
    if unexpected:
        raise RuntimeError(
            "Needs_Review_Recolored/ contains unreferenced PNGs: " + ", ".join(str(p) for p in sorted(unexpected))
        )
    if missing:
        raise RuntimeError(
            "Manifest recolors are missing from staging: " + ", ".join(str(p) for p in sorted(missing))
        )
    return len(actual_paths), padded_count


def verify_missing_masters(
    work_dir: Path,
    jp_dir: Path,
    rows: list[dict[str, str]],
) -> int:
    jp_sources = {path.name.casefold(): path for path in require_name_textures(jp_dir).values()}
    missing_root = (work_dir / "reports/Missing_Masters").resolve()
    missing_rows = [row for row in rows if row.get("bucket") == "MISSING_MASTER"]
    expected_paths: set[Path] = set()

    for row in missing_rows:
        filename = row.get("filename", "")
        copied = Path(row.get("missing_master_path", "")).resolve()
        jp = jp_sources.get(filename.casefold(), jp_dir / filename)
        if missing_root not in copied.parents:
            raise RuntimeError(f"Missing-master copy is not under reports/Missing_Masters/: {copied}")
        if not copied.is_file() or not jp.is_file():
            raise RuntimeError(f"Missing-master JP copy not found for {filename}: {copied}")
        if sha256_file(copied) != sha256_file(jp):
            raise RuntimeError(f"Missing-master copy SHA-256 differs from JP source: {filename}")
        expected_paths.add(copied)

    actual_paths = {p.resolve() for p in missing_root.rglob("*.png")} if missing_root.exists() else set()
    unexpected = actual_paths - expected_paths
    missing = expected_paths - actual_paths
    if unexpected:
        raise RuntimeError("Missing_Masters contains unreferenced PNGs: " + ", ".join(str(p) for p in sorted(unexpected)))
    if missing:
        raise RuntimeError("Manifest MISSING_MASTER files are missing: " + ", ".join(str(p) for p in sorted(missing)))
    return len(actual_paths)


def verify_draft_rendered(
    work_dir: Path,
    jp_dir: Path,
    rows: list[dict[str, str]],
    excluded_draft_ids: Iterable[int] = DEFAULT_HARD_EXCLUDED_DRAFT_IDS,
) -> int:
    """Verify Draft_Rendered/ PNGs: zero-clipping, non-empty alpha, Karin 1185 absent, zero raw JP text."""
    jp_sources = {path.name.casefold(): path for path in require_name_textures(jp_dir).values()}
    draft_root = (work_dir / "reports/Draft_Rendered").resolve()
    excluded_set = frozenset(int(i) for i in excluded_draft_ids)
    expected_paths: set[Path] = set()

    for row in rows:
        tex_id_raw = (row.get("texture_id") or "").strip()
        tex_id = int(tex_id_raw) if tex_id_raw.isdigit() else -1
        is_draft = _is_truthy(row.get("draft_rendered"))

        if tex_id in excluded_set and is_draft:
            raise RuntimeError(f"Hard-excluded texture ID {tex_id} was rendered as a draft in manifest.csv.")

        if not is_draft:
            continue

        if row.get("mapping_status") == "UNMAPPED_JP_NAME" or contains_japanese_script(row.get("base_character") or ""):
            raise RuntimeError(
                f"Unmapped JP guardrail violation: draft rendered for unmapped JP name ({row.get('filename')})."
            )

        filename = row.get("filename", "")
        draft_path = Path(row.get("output_path", "")).resolve()
        jp = jp_sources.get(filename.casefold(), jp_dir / filename)
        if draft_root not in draft_path.parents:
            raise RuntimeError(f"Draft output is not under reports/Draft_Rendered/: {draft_path}")
        if not draft_path.is_file() or not jp.is_file():
            raise RuntimeError(f"Missing draft PNG or JP target for {filename}: {draft_path}")
        jp_w, jp_h = _dimensions(jp)
        if _dimensions(draft_path) != (jp_w, jp_h):
            raise RuntimeError(f"Draft dimensions differ from JP target: {filename}")
        with Image.open(draft_path) as img:
            alpha = img.convert("RGBA").getchannel("A")
            _, max_alpha = alpha.getextrema()
            if max_alpha == 0:
                raise RuntimeError(f"Rendered draft is completely transparent: {filename}")
            bounds = alpha.getbbox()
            if bounds is None or bounds[0] <= 0 or bounds[1] <= 0 or bounds[2] >= jp_w or bounds[3] >= jp_h:
                raise RuntimeError(f"Rendered draft clipped canvas boundary for {filename}: {bounds} in {(jp_w, jp_h)}")
        expected_paths.add(draft_path)

    actual_paths = {p.resolve() for p in draft_root.rglob("*.png")} if draft_root.exists() else set()
    for excluded_id in excluded_set:
        forbidden = f"chara_name_{excluded_id}.png"
        for path in actual_paths:
            if path.name.casefold() == forbidden:
                raise RuntimeError(f"Forbidden draft texture exists on disk: {path}")

    unexpected = actual_paths - expected_paths
    missing = expected_paths - actual_paths
    if unexpected:
        raise RuntimeError("Draft_Rendered contains unreferenced PNGs: " + ", ".join(str(p) for p in sorted(unexpected)))
    if missing:
        raise RuntimeError("Manifest drafts are missing from Draft_Rendered/: " + ", ".join(str(p) for p in sorted(missing)))
    return len(actual_paths)


def validate_name_run(
    active_en_dir: Path,
    work_dir: Path,
    jp_dir: Path,
    global_subdir: str = "Global",
    manual_subdir: str = "Manual",
    excluded_release_dirs: Iterable[str] = ("New folder", "[Dump]", "Template"),
    excluded_draft_ids: Iterable[int] = DEFAULT_HARD_EXCLUDED_DRAFT_IDS,
    check_git_clean: bool = True,
    pre_run_snapshots: Optional[dict[str, dict[str, str]]] = None,
) -> ValidationSummary:
    """Execute the complete fail-fast QA suite on a pipeline run."""
    en_root = active_en_dir.resolve()
    work_root = work_dir.resolve()
    jp_root = jp_dir.resolve()
    manifest_path = work_root / "reports/manifest.csv"

    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing pipeline manifest: {manifest_path}")

    rows = read_manifest(manifest_path)
    if not rows:
        raise ValueError("Name manifest contains 0 assets; run the pipeline with a valid JP Name source.")
    counts = Counter(row.get("bucket", "") for row in rows)

    if check_git_clean:
        verify_protected_git_clean(en_root, protected_subdirs=(global_subdir, manual_subdir))

    if pre_run_snapshots is not None:
        guard = ProtectedFolderGuard(en_root, global_subdir=global_subdir, manual_subdir=manual_subdir)
        violations = guard.verify_snapshots_unchanged(pre_run_snapshots, allow_global_additions=False)
        if violations:
            raise RuntimeError("Protected folder snapshot mismatch:\n" + "\n".join(violations))

    unique_count = verify_unique_active_filenames(en_root, excluded_dirs=excluded_release_dirs)
    va_checked = verify_va_parity(rows)
    staged_exact_count, staged_exact_padded = verify_staged_exact(work_root, jp_root, rows)
    recolor_count, recolor_padded = verify_recolors(work_root, jp_root, rows)
    missing_count = verify_missing_masters(work_root, jp_root, rows)
    draft_count = verify_draft_rendered(work_root, jp_root, rows, excluded_draft_ids=excluded_draft_ids)
    unmapped_count = sum(1 for r in rows if r.get("mapping_status") == "UNMAPPED_JP_NAME")

    return ValidationSummary(
        unique_active_filenames=unique_count,
        va_parity_checked=va_checked,
        staged_exact_count=staged_exact_count,
        staged_exact_padded=staged_exact_padded,
        staged_recolor_count=recolor_count,
        staged_recolor_padded=recolor_padded,
        missing_master_count=missing_count,
        draft_rendered_count=draft_count,
        unmapped_jp_count=unmapped_count,
        bucket_counts=dict(counts),
    )
