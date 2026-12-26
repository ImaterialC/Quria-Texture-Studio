"""Fail-fast QA validator enforcing all Round 6A and provenance safety guarantees."""

from __future__ import annotations

import csv
import re
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Iterable, Optional, Sequence

from PIL import Image

if TYPE_CHECKING:
    from quria.core.typography import FontSpec

from quria.core.config import discover_jp_textures
from quria.core.guards import ProtectedFolderGuard, sha256_file
from quria.core.name_paths import require_name_textures
from quria.core.name_resolver import contains_japanese_script, normalize_voice_jp


DEFAULT_HARD_EXCLUDED_DRAFT_IDS: frozenset[int] = frozenset({1185})
_SERIF_FILENAME_RE = re.compile(r"^chara_serif_(\d+)(?:_(\d+))?\.png$", re.IGNORECASE)
_ALPHASWAP_HASH_SUFFIX_RE = re.compile(
    r"(?:\s*\[[0-9A-Fa-f]{6,}(?:-[0-9A-Fa-f]{6,})?\]|_[0-9A-Fa-f]{10}-[0-9A-Fa-f]{10})$"
)


def _serif_jp_lookup(jp_dir: Path) -> dict[str, Path]:
    return {
        p.name.casefold(): p
        for p in discover_jp_textures(jp_dir, _SERIF_FILENAME_RE)
    }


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


def _alphaswap_collision_key(path: Path) -> str:
    """Normalize a PNG filename the same way AlphaSwap's TextureNameFromFile keys textures."""
    stem = _ALPHASWAP_HASH_SUFFIX_RE.sub("", path.stem).strip()
    return stem


def verify_serif_alphaswap_scope(
    active_serif_dir: Path,
    *,
    plugin_roots: Iterable[Path] = (),
    extra_roots: Iterable[Path] = (),
) -> int:
    """Check active Serif keys against every supplied AlphaSwap-visible root using ordinal semantics."""
    active_root = active_serif_dir.resolve()
    alpha_root = active_root.parent if active_root.name.casefold() == "serif" else active_root
    roots = [
        alpha_root,
        *(Path(root).resolve() for root in plugin_roots),
        *(Path(root).resolve() for root in extra_roots),
    ]
    roots = list(dict.fromkeys(root for root in roots if root.is_dir()))

    active_paths = {
        path.resolve()
        for path in active_root.rglob("*.png")
        if path.name.startswith("chara_serif_")
    } if active_root.is_dir() else set()
    keys: dict[str, list[str]] = {}
    for path in sorted(active_paths):
        keys.setdefault(_alphaswap_collision_key(path), []).append(str(path))

    seen_paths = set(active_paths)
    for root in roots:
        for path in root.rglob("*.png"):
            resolved = path.resolve()
            if resolved in seen_paths or not path.name.startswith("chara_serif_"):
                continue
            seen_paths.add(resolved)
            key = _alphaswap_collision_key(path)
            if key in keys:
                keys[key].append(str(resolved))

    duplicates = {key: paths for key, paths in keys.items() if len(paths) > 1}
    if duplicates:
        details = "\n".join(f"  {key}: {', '.join(paths)}" for key, paths in sorted(duplicates.items()))
        raise RuntimeError(f"Duplicate active texture filenames detected (AlphaSwap exact ordinal scope):\n{details}")
    return len(keys)


def verify_unique_active_filenames(
    en_root: Path,
    excluded_dirs: Iterable[str] = ("New folder", "[Dump]", "Template"),
    *, serif: bool = False,
) -> int:
    """Enforce zero duplicate PNG texture keys across active folders (matching AlphaSwap scope)."""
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
        qualifier = " (case-insensitive portability check)" if serif else ""
        raise RuntimeError(f"Duplicate active texture filenames detected{qualifier}:\n{details}")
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
    *,
    buckets: Iterable[str] = ("MISSING_MASTER",),
    serif: bool = False,
) -> int:
    jp_sources = _serif_jp_lookup(jp_dir) if serif else {
        path.name.casefold(): path for path in require_name_textures(jp_dir).values()
    }
    missing_root = (work_dir / "reports/Missing_Masters").resolve()
    bucket_set = set(buckets)
    missing_rows = [row for row in rows if row.get("bucket") in bucket_set and (row.get("missing_master_path") or "").strip()]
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


def verify_serif_output(
    row: dict[str, str],
    work: Path,
    target: tuple[int, int],
    source_roots: tuple[Path, ...] = (),
    *,
    fallback_fonts: Optional[Sequence[FontSpec]] = None,
    active_en_dir: Optional[Path] = None,
    manual_subdir: str = "Manual",
) -> None:
    """Recheck lossless provenance and reproduce every deterministic Serif proposal."""
    import math
    import tempfile
    from quria.modules.serif.dimensions import centered, measure, read_rgba, review_transform_details
    from quria.modules.serif.layout import render_serif_png, resolve_serif_font

    name = row["filename"]
    path = Path(row["output_path"])
    output = path.resolve()
    match = _SERIF_FILENAME_RE.fullmatch(name)
    if (not match or str(int(match[1])) != row["unit_id"]
            or (f"{int(match[2]):02d}" if match[2] else "base") != row["variant"]):
        raise RuntimeError(f"Serif manifest variant mismatch: {name}")
    draft = _is_truthy(row.get("draft_rendered"))
    exact = row["bucket"] == "EXACT_MATCH"
    action = row.get("dimension_action", "")
    stage = "Staged_Exact_Match" if exact else (
        "reports/Draft_Rendered" if draft else
        ("reports/Unwrapped_Review" if action == "TWO_LINE_UNWRAPPED" else "reports/Squeezed_Review")
    )
    if row.get("mapping_status") == "TEXT_TOO_LONG":
        raise RuntimeError(f"Serif layout exceeds the safe fit floor; manual layout review is required: {name}")
    root = work.resolve() / stage
    if (not output.is_file() or output.parent.parent != root or output.name != name
            or output.parent.name != row["folder_name"] or path.is_symlink() or path.absolute() != output):
        raise RuntimeError(f"Unexpected or missing Serif output: {output}")
    result = read_rgba(output)
    box = result.getchannel("A").getbbox()
    if (result.size != target or not box
            or not (0 <= box[0] <= box[2] <= target[0] and 0 <= box[1] <= box[3] <= target[1])):
        raise RuntimeError(f"Invalid Serif dimensions or full-canvas bounds: {name}")

    scale = float(row.get("scale_x") or 1.0)
    resize_scale = float(row.get("resize_scale") or 1.0)
    height_ratio = float(row.get("height_ratio") or 1.0)
    limit_exceeded = _is_truthy(row.get("limit_exceeded"))
    minimum_height_ratio = max(1, round(target[1] * 0.50)) / target[1]
    if not (0 < scale <= 1.0 and minimum_height_ratio <= height_ratio <= 1.0 and resize_scale > 0):
        raise RuntimeError(f"Invalid Serif fit metrics: {name}")
    if limit_exceeded:
        if scale >= 0.10 or not math.isclose(height_ratio, minimum_height_ratio, abs_tol=1e-9) or row.get("problem") != "OVER_LIMIT_PROPOSAL":
            raise RuntimeError(f"Invalid OVER_LIMIT_PROPOSAL metrics: {name}")
    elif scale < 0.10:
        raise RuntimeError(f"Invalid Serif squash floor: {name}")

    source_value = str(row.get("source_en_path") or "").strip()
    source = Path(source_value) if source_value else None
    if source is not None:
        src_match = _SERIF_FILENAME_RE.fullmatch(source.name)
        if (not src_match or int(match[1]) != int(src_match[1])
                or int(match[2] or -1) != int(src_match[2] or -1)):
            raise RuntimeError(f"Serif source variant mismatch: {name}")
        if (source.resolve().is_relative_to(work.resolve()) or source.is_symlink()
                or not source.is_file()
                or (source_roots and not any(source.resolve().is_relative_to(root.resolve()) for root in source_roots))
                or (row.get("source_sha256") and sha256_file(source) != row["source_sha256"])):
            raise RuntimeError(f"Invalid or changed original Serif source: {name}")
    elif not draft:
        raise RuntimeError(f"Missing original Serif source: {name}")

    if source is not None and not draft:
        # Staged_Exact_Match (-> Global/) and Re_Fit review outputs must derive only from
        # official Global/Crunchyroll/External sources, never from Manual/ or loose root files.
        en_label = (row.get("en_source_label") or "").strip()
        if en_label.startswith(("Patch — Root Manual", "Patch — Manual/")):
            raise RuntimeError(f"Non-official Serif source ({en_label}) cannot enter {stage}: {name}")
        if active_en_dir is not None and source.resolve().is_relative_to(active_en_dir.resolve()):
            rel_parts = source.resolve().relative_to(active_en_dir.resolve()).parts
            if len(rel_parts) == 1 or rel_parts[0].casefold() in {manual_subdir.casefold(), "custom", "re_fit", "re_image", "re_color"}:
                raise RuntimeError(
                    f"Non-official Serif source ({'/'.join(rel_parts)}) cannot enter {stage}: {name}"
                )

    if draft:
        text = row["target_text_en"].strip()
        font_size = int(row["font_size"])
        font_floor = 16 if target[1] <= 32 else 20
        font_ceiling = max(font_floor, round(target[1] * 0.94))
        if (exact or row["bucket"] not in {"MISSING_MASTER", "SPECIAL_STYLE_REVIEW"}
                or row["mapping_status"] == "UNMAPPED_TEXT"
                or not text or contains_japanese_script(text) or len(text.splitlines()) != 1
                or "\\n" in text or not font_floor <= font_size <= font_ceiling
                or box[3] - box[1] > target[1]):
            raise RuntimeError(f"Invalid single-line Serif draft: {name}")
        if (row.get("missing_glyphs") or "").strip():
            raise RuntimeError(
                f"Missing glyph (tofu) recorded in Serif draft {name}: {row.get('missing_glyphs')}"
            )
        font_value = str(row.get("font_path") or "")
        font_path = Path(font_value) if font_value else resolve_serif_font()
        if font_path is None or not font_path.is_file():
            raise RuntimeError(f"Missing Serif draft font for deterministic validation: {name}")
        with tempfile.TemporaryDirectory(prefix="quria-serif-qa-") as temp:
            expected_path = Path(temp) / name
            meta = render_serif_png(
                text,
                target[0],
                target[1],
                font_path,
                expected_path,
                fallback_fonts=fallback_fonts,
            )
            expected = read_rgba(expected_path)
        if meta.get("missing_glyphs"):
            raise RuntimeError(
                f"Missing glyph (tofu) detected in Serif draft {name}: {''.join(meta['missing_glyphs'])}"
            )
        if (expected.tobytes() != result.tobytes()
                or meta["font_size"] != font_size
                or not math.isclose(meta["scale_x"], scale, rel_tol=0, abs_tol=1e-9)
                or not math.isclose(meta["resize_scale"], resize_scale, rel_tol=0, abs_tol=1e-9)
                or not math.isclose(meta["height_ratio"], height_ratio, rel_tol=0, abs_tol=1e-9)
                or bool(meta["limit_exceeded"]) != limit_exceeded
                or meta["action"] != action):
            raise RuntimeError(f"Changed or non-deterministic Serif draft pixels: {name}")
        if sha256_file(output) != row["output_sha256"]:
            raise RuntimeError(f"Changed Serif output: {name}")
        return

    assert source is not None
    original = read_rgba(source)
    if not exact:
        expected = review_transform_details(original, target)
        if (expected.image is None or expected.action != action
                or not math.isclose(expected.scale_x, scale, rel_tol=0, abs_tol=1e-9)
                or not math.isclose(expected.resize_scale, resize_scale, rel_tol=0, abs_tol=1e-9)
                or not math.isclose(expected.height_ratio, height_ratio, rel_tol=0, abs_tol=1e-9)
                or expected.limit_exceeded != limit_exceeded
                or expected.image.tobytes() != result.tobytes()):
            raise RuntimeError(f"Changed reviewed Serif pixels: {name}")
        if sha256_file(output) != row["output_sha256"]:
            raise RuntimeError(f"Changed Serif output: {name}")
        return

    fit = measure(original, target)
    if (fit.action not in {"EXACT", "PAD", "REFRAME"} or fit.action != action
            or fit.two_line or _is_truthy(row.get("suspected_two_line"))
            or not math.isclose(scale, 1.0, abs_tol=1e-9)
            or not math.isclose(resize_scale, 1.0, abs_tol=1e-9)
            or not math.isclose(height_ratio, 1.0, abs_tol=1e-9)
            or limit_exceeded):
        raise RuntimeError(f"Ineligible Serif source for lossless {stage}: {name}")
    if fit.action == "EXACT":
        if sha256_file(output) != sha256_file(source):
            raise RuntimeError(f"Changed exact Serif copy: {name}")
    elif centered(original, fit, target).tobytes() != result.tobytes():
        raise RuntimeError(f"Changed centered Serif pixels: {name}")
    if sha256_file(output) != row["output_sha256"]:
        raise RuntimeError(f"Changed Serif output: {name}")


def verify_serif_staging(
    work: Path,
    jp: Path,
    rows: list[dict[str, str]],
    source_roots: tuple[Path, ...] = (),
    *,
    active_en_dir: Optional[Path] = None,
    manual_subdir: str = "Manual",
) -> tuple[int, int, int]:
    """Check current pixels and account for every staging file, including stale copies."""
    lookup = _serif_jp_lookup(jp)
    expected = set()
    exact = padded = drafts = 0
    for row in rows:
        name = row["filename"]
        original = lookup.get(name.casefold())
        if not original:
            raise RuntimeError(f"Missing JP Serif: {name}")
        if row["bucket"] == "EXISTING":
            en = Path(row["source_en_path"])
            target = _dimensions(original)
            sizes = f"{target[0]}x{target[1]}"
            if (not en.is_file() or _dimensions(en) != target or row["en_dimensions"] != sizes
                    or row["jp_dimensions"] != sizes or _is_truthy(row.get("suspected_two_line"))):
                raise RuntimeError(f"Invalid EXISTING Serif dimensions or layout: {name}")
        if row["bucket"] == "EXACT_MATCH" or row.get("output_path") or _is_truthy(row.get("draft_rendered")):
            verify_serif_output(
                row,
                work,
                _dimensions(original),
                source_roots,
                active_en_dir=active_en_dir,
                manual_subdir=manual_subdir,
            )
            expected.add(Path(row["output_path"]).resolve())
            exact += row["bucket"] == "EXACT_MATCH"
            padded += _is_truthy(row.get("padded"))
            drafts += _is_truthy(row.get("draft_rendered"))
    for stage in ("Staged_Exact_Match", "reports/Squeezed_Review", "reports/Unwrapped_Review", "reports/Draft_Rendered"):
        for png in (work / stage).rglob("*.png"):
            if png.resolve() not in expected:
                raise RuntimeError(f"Unreferenced Serif output: {png}")
    return exact, padded, drafts


def validate_serif_run(
    active_en_dir: Path,
    work_dir: Path,
    jp_dir: Path,
    global_subdir: str = "Global",
    manual_subdir: str = "Manual",
    excluded_release_dirs: Iterable[str] = ("New folder", "[Dump]", "Template"),
    check_git_clean: bool = True,
    pre_run_snapshots: Optional[dict[str, dict[str, str]]] = None,
    reference_root: Optional[Path] = None,
) -> ValidationSummary:
    """Execute the fail-fast QA suite on a Serif pipeline run."""
    en_root = active_en_dir.resolve()
    work_root = work_dir.resolve()
    jp_root = jp_dir.resolve()
    manifest_path = work_root / "reports/manifest.csv"

    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing Serif pipeline manifest: {manifest_path}")

    rows = read_manifest(manifest_path)
    counts = Counter(row.get("bucket", "") for row in rows)

    if check_git_clean:
        verify_protected_git_clean(en_root, protected_subdirs=(global_subdir, manual_subdir, "Crunchyroll"))

    if pre_run_snapshots is not None:
        guard = ProtectedFolderGuard(
            en_root,
            global_subdir=global_subdir,
            manual_subdir=manual_subdir,
            readonly_fallback_subdirs=("Crunchyroll",),
        )
        violations = guard.verify_snapshots_unchanged(pre_run_snapshots, allow_global_additions=False)
        if violations:
            raise RuntimeError("Protected folder snapshot mismatch:\n" + "\n".join(violations))

    # The exact AlphaSwap scan includes all of Alpha/ and any discoverable plugin root.
    plugin_roots: list[Path] = []
    for ancestor in (en_root, *en_root.parents):
        for candidate in (
            ancestor / "BepInEx" / "plugins" / "AlphaSwap",
            ancestor / "plugins" / "AlphaSwap",
            ancestor / "AlphaSwap",
        ):
            if candidate.is_dir():
                plugin_roots.append(candidate.resolve())
    verify_serif_alphaswap_scope(en_root, plugin_roots=plugin_roots)

    # Keep the stricter case-insensitive check within active Serif as a portability guard.
    del excluded_release_dirs
    unique_count = verify_unique_active_filenames(en_root, excluded_dirs=(), serif=True)
    exact_count, padded_count, draft_count = verify_serif_staging(
        work_root,
        jp_root,
        rows,
        tuple(p for p in (en_root, reference_root) if p),
        active_en_dir=en_root,
        manual_subdir=manual_subdir,
    )
    missing_count = verify_missing_masters(
        work_root, jp_root, rows, buckets=("MISSING_MASTER", "UNMAPPED_TEXT", "SPECIAL_STYLE_REVIEW"), serif=True
    )
    unmapped_count = sum(
        1 for r in rows if r.get("bucket") == "UNMAPPED_TEXT" or r.get("mapping_status") == "UNMAPPED_TEXT"
    )

    return ValidationSummary(
        unique_active_filenames=unique_count,
        va_parity_checked=0,
        staged_exact_count=exact_count,
        staged_exact_padded=padded_count,
        staged_recolor_count=0,
        staged_recolor_padded=0,
        missing_master_count=missing_count,
        draft_rendered_count=draft_count,
        unmapped_jp_count=unmapped_count,
        bucket_counts=dict(counts),
    )
