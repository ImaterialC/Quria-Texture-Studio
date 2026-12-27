"""Incremental local transcription of Serif pipeline results. No staging or override writes."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from importlib.util import find_spec
from pathlib import Path

from quria.core.config import QuriaConfig
from quria.core.database import source_lock
from quria.core.guards import sha256_file
from quria.core.name_resolver import contains_japanese_script
from quria.core.plugin import BUCKET_UNMAPPED_TEXT, TriageDecision
from quria.core.validator import read_manifest
from quria.modules.serif import _ocr_worker
from quria.modules.serif.assets import (
    format_variant_key,
    parse_serif_filename,
    variant_display_label,
)
from quria.modules.serif.dictionary import SerifCsv, writable_dictionary
from quria.modules.serif.module import resolve_character_text_dir
from quria.modules.serif.text_resolver import SerifTextResolver


@dataclass
class OcrResult:
    dictionary_path: str
    schema_version: int = 1
    engine: str = "none"
    scanned: int = 0
    transcribed: int = 0
    auto_resolved: int = 0
    suspects: dict[str, str] = field(default_factory=dict)
    failures: dict[str, str] = field(default_factory=dict)
    updates: dict[str, dict[str, str]] = field(default_factory=dict)

    def summary(self) -> str:
        status = "saved to" if self.transcribed else "no changes to"
        return (
            f"OCR ({self.engine}): {self.scanned} scanned, {self.transcribed} transcribed, "
            f"{self.auto_resolved} auto-resolved EN, {len(self.suspects)} suspect, "
            f"{len(self.failures)} failed; {status} {self.dictionary_path}"
        )


def normalize_ocr(text: str) -> str:
    text = re.sub(r"\s+", "", text.replace("\\n", ""))
    text = text.translate(str.maketrans("!?~", "！？～"))
    return re.sub(r"[.．]{3}", "…", text)


def suspect_reason(text: str) -> str:
    """Manga OCR supplies no confidence score. Flag audit heuristics for human review."""
    reasons = []
    if len(text) < 4 or not contains_japanese_script(text):
        reasons.append("short or missing Japanese")
    if re.search(r"[a-zA-Z0-9:：;；/\\|=_^<>@#$%&*\[\]{}【】.．�]", text):
        reasons.append("unusual characters")
    if re.search(r"[ァ-ヶー]一|一一|[ぁ-んァ-ヶ！？、。]一[ぁ-んァ-ヶ]|(?:^|[、。！？])[ぁ-ん][ァ-ヶー]{2,}", text):
        reasons.append("possible glyph confusion")
    return ", ".join(reasons)


def _recognize(config: QuriaConfig, paths: list[str]) -> tuple[str, list[dict[str, str]]]:
    launcher = config.ocr.python
    args = config.ocr.python_args
    if launcher and ("/" in launcher or "\\" in launcher):
        launcher = str(config.resolve_path(launcher))
    if not launcher and not args:
        if find_spec("manga_ocr") is not None:
            return "manga_ocr", _ocr_worker.recognize(paths)
        venv = config.base_dir / "_work" / "venv_ocr"
        for candidate in (venv / "Scripts/python.exe", venv / "bin/python"):
            if candidate.is_file():
                launcher = str(candidate)
                break
        else:
            raise RuntimeError("Manga OCR not installed. Set ocr.python to a local manga-ocr interpreter.")
    command = [launcher or sys.executable, *args, "-I", "-X", "utf8", str(Path(_ocr_worker.__file__).resolve())]
    try:
        proc = subprocess.run(
            command, input=json.dumps(paths), capture_output=True, encoding="utf-8", errors="replace",
            shell=False, timeout=min(3600, 120 + 30 * len(paths)),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"Cannot complete local OCR. Check ocr.python and ocr.python_args. {exc}") from exc
    if proc.returncode:
        raise RuntimeError(f"Local OCR worker failed ({proc.returncode}). Check ocr.python. {proc.stderr[-600:]}")
    try:
        response = json.loads(proc.stdout)
    except ValueError as exc:
        raise RuntimeError("Invalid JSON from local OCR worker. Check ocr.python.") from exc
    if isinstance(response, dict) and response.get("error"):
        raise RuntimeError(str(response["error"]))
    results = response.get("results") if isinstance(response, dict) else None
    if not isinstance(results, list) or len(results) != len(paths) or not all(
        isinstance(item, dict) and set(item) in ({"text"}, {"error"})
        and isinstance(item.get("text", item.get("error")), str) for item in results
    ):
        raise RuntimeError("Incomplete local OCR response. No dictionary changes made.")
    return "manga_ocr (subprocess)", results


def _transcription(item: dict[str, str]) -> str:
    if "error" in item:
        raise ValueError(item["error"])
    text = normalize_ocr(item["text"])
    if not text:
        raise ValueError("Empty OCR result")
    return text


def ocr_single_serif_image(path: Path, config: QuriaConfig) -> str:
    """Read one banner for the editor. Only an explicit dialog save can create an override."""
    _, items = _recognize(config, [str(path.resolve())])
    return _transcription(items[0])


@dataclass(frozen=True)
class _Target:
    key: tuple[int, str]
    path: Path
    digest: str
    name: str
    name_jp: str


def _targets(config: QuriaConfig, decisions: Iterable[TriageDecision] | None, ids: set[int] | None,
             overwrite_jp: bool, resolver: SerifTextResolver, result: OcrResult) -> list[_Target]:
    if decisions is None:
        manifest = config.work_path_for("serif") / "reports/manifest.csv"
        if not manifest.is_file():
            raise FileNotFoundError(f"Run the Serif pipeline first. Missing {manifest}")
        rows = read_manifest(manifest)
    else:
        rows = [vars(d) for d in decisions]
    if not rows:
        raise ValueError("No results. Run the Serif pipeline first.")
    required = {"filename", "unit_id", "variant", "bucket", "mapping_status", "source_text_jp",
                "jp_path", "jp_sha256", "unit_name", "unit_name_jp"}
    if any(not required.issubset(row) or any(row[k] is None for k in required) for row in rows):
        raise ValueError("Incomplete Serif results. Run the Serif pipeline again.")
    root = config.jp_source_for("serif").resolved_local_path(config.base_dir)
    if not root or not root.is_dir():
        raise ValueError("Configure a local JP Serif texture folder before OCR.")
    targets = []
    seen = set()
    for row in rows:
        filename = row["filename"]
        parsed = parse_serif_filename(filename)
        if not parsed:
            raise ValueError(f"Invalid Serif pipeline filename: {filename}")
        uid, variant = parsed
        if ids is not None and uid not in ids:
            continue
        key = (uid, format_variant_key(variant))
        if key in seen or int(row["unit_id"]) != uid or row["variant"] != key[1]:
            raise ValueError(f"Ambiguous Serif pipeline identity: {filename}")
        seen.add(key)
        unmapped = row["bucket"] == BUCKET_UNMAPPED_TEXT and row["mapping_status"] == "UNMAPPED_TEXT"
        if not unmapped and not (
            overwrite_jp and row["mapping_status"] == "MAPPED" and row.get("source_text_jp")
            and not row.get("source_en_path") and not row.get("active_en_path")
        ):
            continue
        if key in resolver.override_entries:
            continue
        current = resolver.resolve(*key)
        if not overwrite_jp and (current.resolved or current.jp_text or row.get("source_text_jp", "").strip()):
            continue
        result.scanned += 1
        path = Path(row["jp_path"]).resolve()
        try:
            if (path.name != filename or not path.is_relative_to(root) or
                    sha256_file(path) != row["jp_sha256"]):
                raise ValueError("Stale JP path or digest. Run the Serif pipeline again.")
        except (ValueError, OSError) as error:
            result.failures[filename] = str(error)
            continue
        targets.append(_Target(key, path, row["jp_sha256"], row["unit_name"], row["unit_name_jp"]))
    if ids:
        for missing in sorted(ids - {key[0] for key in seen}):
            result.failures[str(missing)] = "Unit missing from Serif results. Run the pipeline again."
    return targets


def run_serif_ocr(config: QuriaConfig, *, decisions: Iterable[TriageDecision] | None = None,
                  ids: set[int] | None = None, overwrite_jp: bool = False) -> OcrResult:
    path = writable_dictionary(config)
    result = OcrResult(str(path))
    with source_lock(path, scope="serif-csv"):
        table = SerifCsv(path)
        resolver = SerifTextResolver(
            overrides_path=config.serif_overrides_path, dictionary_path=path,
            character_text_dir=resolve_character_text_dir(
                config, config.sources.name_dictionary.resolved_local_path(config.base_dir)
            ),
        )
        targets = _targets(config, decisions, ids, overwrite_jp, resolver, result)
        if not targets:
            return result
        result.engine, items = _recognize(config, [str(t.path) for t in targets])
        for target, item in zip(targets, items, strict=True):
            filename = target.path.name
            try:
                jp = _transcription(item)
                if sha256_file(target.path) != target.digest:
                    raise ValueError("JP image changed during OCR. Run the Serif pipeline again.")
            except (ValueError, OSError) as exc:
                result.failures[filename] = str(exc)
                continue
            reason = suspect_reason(jp)
            if reason:
                result.suspects[filename] = reason
            uid, variant = target.key
            match = resolver.resolve_transcription(jp)
            # Existing dictionaries can contain Manga OCR's original full-width dots.
            if not match.resolved and item["text"] != jp:
                match = resolver.resolve_transcription(item["text"])
            existing = table.get(table.index.get(target.key, {}), "en_text")
            if match.resolved and not existing:
                result.auto_resolved += 1
            en = existing or match.en_text
            if contains_japanese_script(en):
                # Preserve the original cell, but never advertise it as usable English.
                en = ""
            table.update(target.key, {
                "filename": filename, "unit_id": str(uid), "variant": variant,
                "variant_label": variant_display_label(variant), "character_en": target.name,
                "character_jp": target.name_jp, "jp_text": jp, "jp_source": "manga_ocr_chunk",
                "en_text": en, "status": "EN_READY" if en else "OCR_DONE_NEEDS_TL",
            }, overwrite_jp=overwrite_jp)
            result.updates[filename] = {"jp_text": jp, "en_text": en}
            result.transcribed += 1
        if result.transcribed:
            table.save()
    return result
