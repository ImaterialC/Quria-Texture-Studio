"""Offline, fixed-grid experiment for the archived Name QC benchmark."""

from __future__ import annotations

import csv
from dataclasses import asdict
import hashlib
from itertools import product
import json
from pathlib import Path
import sys

from PIL import Image, ImageFont, features, __version__ as pillow_version

from quria.core import typography
from quria.core.config import QuriaConfig
from quria.core.guards import ProtectedPathError, sha256_file
from quria.core.name_resolver import contains_japanese_script
from quria.core.typography import NameRenderProfile, render_draft_png, resolve_name_profile
from quria.modules.name import calibration_metrics as metrics, calibration_selection as scoring, qc
from quria.modules.name.assets import assert_reference_isolated

RUN = "20261213T192448Z-hpbcfw0l"
CLEAN = (1002, 1001, 1054, 1088, 1087, 1119)
MANIFEST_HASH = "fb85f3edff74e92b7a09be6f90eb3332ac2ddb55d47e0e6e2b93358827cd1799"
META_HASH = "2dbc0f67e4fac09553fd2d977504d9e7a1cc0dbad2c0a97664e184f8e9ad315d"


def fingerprint(data) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _save(path: Path, data, *, freeze: bool = False) -> None:
    contents = json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
    if freeze and path.exists():
        if path.read_text(encoding="utf-8") != contents:
            raise ValueError(f"Frozen evidence changed: {path.name}")
        return
    tmp = path.with_suffix(".tmp")
    tmp.write_text(contents, encoding="utf-8")
    tmp.replace(path)


def _csv(path: Path, rows: list[dict]) -> None:
    columns = list(dict.fromkeys(k for row in rows for k in row))
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def grid(fonts: list[Path]) -> dict[str, NameRenderProfile]:
    profiles = {}
    geometries = ((1.0, 4, 2), (.95, 3, 1.5), (.92, 2, 1))
    shadows = ((3.5, 1.3, .65), (4, 1.7, .75))
    capsules = ((84, 5, 165), (85, 6, 180))
    for font in fonts[:3]:
        digest = sha256_file(font)
        for geo, shadow, capsule, adjusted in product(geometries, shadows, capsules, (False, True)):
            p = NameRenderProfile(str(font), digest, *geo, *shadow, *capsule, adjusted)
            params = asdict(p)
            del params["font"]  # Installation location must not break a tie.
            profiles[fingerprint(params)] = p
    return profiles


def _fonts(archived: Path, override: Path | None) -> list[Path]:
    candidates = [override] if override else [
        archived, archived.with_name("Nunito-Bold.ttf"), archived.with_name("NunitoSans_10pt-Bold.ttf"),
        archived.with_name("segoeuib.ttf"), typography.resolve_draft_font(),
    ]
    found = {}
    for path in candidates:
        if not path or not path.is_file():
            if override:
                raise FileNotFoundError(f"Font file not found: {override}")
            continue
        family, style = ImageFont.truetype(str(path), 32).getname()
        label = (family + " " + style).lower()
        if ("bold" not in label or any(x in label for x in ("narrow", "condensed", "italic", "oblique"))
                or typography.find_missing_glyphs("VA: ŌōŪū", path, ())):
            continue
        found.setdefault(sha256_file(path), path.resolve())
        if len(found) == 3:
            break
    if not found:
        raise ValueError("No compatible upright non-condensed Bold font with macrons")
    return list(found.values())


def _read(path: Path) -> Image.Image:
    with Image.open(path) as image:
        return image.convert("RGBA")


def _problem(run: Path, r: dict, excluded: set[int]) -> str:
    tid = r["id"]
    if r["status"] != "RENDERED":
        return r["status"] or "UNRENDERED"
    if tid == 1185 or tid in excluded:
        return "EXCLUDED_ID"
    if (r["filename"] != f"chara_name_{tid}.png" or r["run_id"] != RUN
            or r["dimensions"] not in ("256x128", "512x128")
            or r["target_style"] not in ("PINK", "GOLDEN")
            or r["reference_palette"] != r["target_style"]
            or not r["display_name"].strip() or not r["voice_en"].strip()
            or contains_japanese_script(r["display_name"] + r["voice_en"].replace("・", "").replace("･", ""))):
        return "INCOMPATIBLE"
    try:
        for folder, key in (("Original", "reference_sha256"), ("Generated", "candidate_sha256")):
            path = run / folder / r["filename"]
            if sha256_file(path) != r[key]:
                return "HASH_MISMATCH"
            image = _read(path)
            if f"{image.width}x{image.height}" != r["dimensions"]:
                return "DIMENSION_MISMATCH"
            metrics.geometry(image)
    except (OSError, ValueError):
        return "MALFORMED"
    return ""


def inventory(run: Path, rows: dict[int, dict], excluded: set[int]) -> list[dict]:
    """Freeze exclusions using metadata and input integrity only, before rendering."""
    clean = [rows[i] for i in CLEAN]
    labels = {}
    for r in rows.values():
        if r["status"] == "RENDERED":
            labels.setdefault(r["reference_sha256"], set()).add(
                (r["display_name"], r["voice_en"], r["dimensions"], r["target_style"]))
    seen = {}
    result = []
    for i, r in sorted(rows.items()):
        issue = _problem(run, r, excluded)
        digest = r["reference_sha256"]
        if i in CLEAN:
            if issue:
                raise ValueError(f"Invalid clean pair {i}: {issue}")
            reason = "CLEAN"
        elif issue:
            reason = issue
        elif len(labels[digest]) != 1:
            reason = "CONFLICTING_LABELS"
        elif any(r[key] == c[key] for c in clean for key in ("display_name", "voice_en", "reference_sha256")):
            reason = "REPEATED_IDENTITY"
        elif digest in seen:
            reason = f"DUPLICATE_OF_{seen[digest]}"
        else:
            reason = "REGRESSION"
            seen[digest] = i
        result.append({"id": i, "reason": reason, "reference": digest, "control": r["candidate_sha256"]})
    return result


def _entry(row: dict, key: str) -> dict:
    return {"id": row["id"], "profile": key, "character": row["display_name"],
            "palette": row["target_style"], "dimensions": row["dimensions"], "error": ""}


def evaluate(root: Path, run: Path, row: dict, key: str, profile: NameRenderProfile | None,
             archived: Path) -> dict:
    """One immutable-input cache entry per profile and texture. Cache invalid renders too."""
    folder = root / key
    folder.mkdir(exist_ok=True)
    dest = folder / row["filename"]
    record = dest.with_suffix(".json")
    result = _entry(row, key)
    token = fingerprint([root.name, key, row["id"], row["reference_sha256"], row["candidate_sha256"]])
    if record.exists():
        saved = json.loads(record.read_text(encoding="utf-8"))
        if (saved["token"] == token and saved["digest"] == fingerprint(saved["result"])
                and (saved["result"]["error"] or (dest.is_file() and sha256_file(dest) == saved["png"]))):
            return saved["result"]

    original = _read(run / "Original" / row["filename"])
    baseline = run / "Generated" / row["filename"]
    font, mode = archived, "ROUND6A"
    if profile:
        font, profile, mode = resolve_name_profile(profile)
    result["mode"] = mode
    result["font"] = str(font)
    try:
        render_draft_png(row["display_name"], *original.size, row["target_style"], font,
                         dest, row["voice_en"], profile=profile)
        output = _read(dest)
        if mode == "ROUND6A":
            if output.tobytes() != _read(baseline).tobytes():
                raise RuntimeError(f"Round 6A failed to reproduce archived pixels for {row['id']}")
        elif mode != "CALIBRATED":
            raise ValueError("Fallback render cannot count as calibrated")
        else:
            metrics.check_output(output)
        result.update(metrics.pair_metrics(original, output))
    except ValueError as exc:
        if mode == "ROUND6A":
            raise
        result["error"] = str(exc)
    _save(record, {"token": token, "result": result, "digest": fingerprint(result),
                   "png": sha256_file(dest) if dest.exists() else None})
    return result


def _sheets(root: Path, run: Path, rows: dict, winner: str) -> None:
    details = {}
    sheet = Image.new("RGB", (5 * 256, len(CLEAN) * 128))
    for n, tid in enumerate(CLEAN):
        name = rows[tid]["filename"]
        images = [_read(base / name) for base in (run / "Original", root / "round6a", root / winner)]
        details[tid] = {label: metrics.diagnostics(im) for label, im in
                        zip(("reference", "round6a", "candidate"), images)}
        sheet.paste(metrics.comparison(images), (0, n * 128))
    _save(root / "diagnostics.json", details)
    sheet.save(root / "review-1x.png")
    sheet.resize((sheet.width * 4, sheet.height * 4), Image.Resampling.NEAREST).save(root / "review-4x.png")


def _regression(root: Path, run: Path, eligible: list[dict], key: str,
                profile: NameRenderProfile, font: Path) -> tuple[dict, list[str]]:
    controls, candidates = [], []
    for row in eligible:
        name = row["filename"]
        control = _entry(row, "round6a")
        control.update(metrics.pair_metrics(_read(run / "Original" / name), _read(run / "Generated" / name)))
        controls.append(control)
        candidates.append(evaluate(root, run, row, key, profile, font))
    _csv(root / "regression.csv", controls + candidates)
    results = {"eligible": len(eligible), "control": scoring.breakdown(controls),
               "winner": scoring.breakdown(candidates)}
    return results, scoring.regression_failures(controls, candidates)


def _prepare(config: QuriaConfig, run: Path) -> tuple:
    assert_reference_isolated(config)
    work = config.work_path_for("name").resolve()
    base = work / "reports" / "Calibration"
    if base.resolve() != base or base == run or run in base.parents or base in run.parents:
        raise ProtectedPathError("Calibration output must be isolated from original evidence")
    manifest = run / "qc_manifest.csv"
    if sha256_file(manifest) != MANIFEST_HASH or sha256_file(run / "run.json") != META_HASH:
        raise ValueError(f"Expected the original archived manifest and metadata from {RUN}")
    meta = json.loads((run / "run.json").read_text(encoding="utf-8"))
    with manifest.open(encoding="utf-8-sig", newline="") as stream:
        rows = {int(r["texture_id"]): dict(r, id=int(r["texture_id"])) for r in csv.DictReader(stream)}
    frozen = inventory(run, rows, set(config.options.excluded_draft_ids))
    archived = Path(meta["font"])
    if not archived.is_file():
        archived = config.font_file_path or typography.resolve_draft_font()
    if not archived or sha256_file(archived) != meta["font_sha256"]:
        raise ValueError("Exact archived Bold font required for control reproduction")
    fonts = _fonts(archived, config.font_file_path)
    profiles = grid(fonts)
    fallbacks = {str(s.path): sha256_file(s.path) for s in typography.resolve_symbol_fallback_fonts()}
    session = {
        "run": meta, "manifest": MANIFEST_HASH, "inventory": frozen,
        "profiles": {key: asdict(p) for key, p in profiles.items()},
        "round6a": {"font": str(archived), "sha256": meta["font_sha256"]},
        "fallbacks": fallbacks, "python": sys.version, "pillow": pillow_version,
        "freetype": features.version("freetype2"), "raqm": features.version("raqm"),
        "sources": {file.name: sha256_file(file) for file in
                    (Path(__file__), Path(typography.__file__), Path(qc.__file__),
                     Path(metrics.__file__), Path(scoring.__file__))},
    }
    root = base / fingerprint(session)
    if root.resolve() != root or (root.exists() and any(p.resolve() != p for p in root.rglob("*"))):
        raise ProtectedPathError("Redirected calibration cache")
    root.mkdir(parents=True, exist_ok=True)
    _save(root / "session.json", session, freeze=True)
    _csv(root / "eligibility.csv", frozen)
    eligible = [rows[r["id"]] for r in frozen if r["reason"] == "REGRESSION"]
    return root, rows, eligible, archived, profiles


def run_calibration(config: QuriaConfig, baseline_run: Path | None = None) -> tuple[Path, str]:
    """No live DB, network, active assets, normal QC aliases or selection files."""
    run = (baseline_run or config.work_path_for("name") / "reports" / "QC" / "runs" / RUN).resolve()
    root, rows, eligible, font, profiles = _prepare(config, run)
    controls = [evaluate(root, run, rows[i], "round6a", None, font) for i in CLEAN]
    candidates = [evaluate(root, run, rows[i], key, profile, font)
                  for key, profile in sorted(profiles.items()) for i in CLEAN]
    _csv(root / "scores.csv", controls + candidates)
    locked = scoring.selections(candidates)
    _save(root / "selection.json", locked, freeze=True)
    cv = scoring.validate_folds(locked, candidates, controls)
    key = locked["winner"]
    chosen = [r for r in candidates if r["profile"] == key]
    failures = scoring.clean_failures(controls, chosen, cv)
    report = {"control": scoring.summary(controls), "candidate": scoring.summary(chosen),
              "control_groups": scoring.breakdown(controls), "candidate_groups": scoring.breakdown(chosen),
              "cross_validation": cv, "selection": locked, "regression": None}
    if key:
        _sheets(root, run, rows, key)
        report["regression"], errors = _regression(root, run, eligible, key, profiles[key], font)
        failures.extend(errors)

    verdict = "FAILED_GATES" if failures else "PENDING_VISUAL_REVIEW"
    _save(root / "report.json", {**report, "verdict": verdict, "failures": failures})
    lines = ["# Name calibration", "", verdict, "", "Round 6A remains active.",
             f"Selected profile: {key or 'none'}. Eligible archive pairs: {len(eligible)}.",
             "Repository Global fallback may contain edited images.", "",
             "| Six-pair metric | Round 6A | Candidate |", "|---|---:|---:|"]
    for field in ("iou", "mae", "width", "name_top", "va_top"):
        value = f"{report['candidate'][field]:.3f}" if key else "Unavailable"
        lines.append(f"| {field} | {report['control'][field]:.3f} | {value} |")
    lines.extend(["", "## Unmet numerical gates", ""])
    lines.extend([f"- {item}" for item in failures] or ["None. Visual review is still required."])
    if key:
        lines.extend(["", "Inspect the review sheets and diagnostics before any adoption decision.",
                      "Columns show Global, Round 6A, candidate, absolute alpha error and red/cyan contours.",
                      "Rows follow " + ", ".join(map(str, CLEAN)) + "."])
    (root / "verdict.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return root, verdict
