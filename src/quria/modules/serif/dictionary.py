"""Lossless column and row handling for local Serif dictionary updates."""

from __future__ import annotations

import csv
import io
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from quria.core.config import QuriaConfig
from quria.core.guards import ProtectedPathError
from quria.modules.serif.text_resolver import _parse_entry_key

MASTER_FIELDS = (
    "filename", "unit_id", "variant", "variant_label", "character_en", "character_jp",
    "jp_text", "jp_source", "en_text", "lore_notes", "status",
)
_ALIASES = {
    "jp_text": ("source_text_jp", "jp"),
    "en_text": ("target_text_en", "en"),
    "character_en": ("character",),
}


def writable_dictionary(config: QuriaConfig) -> Path:
    spec = config.sources.serif_dictionary
    path = config.serif_dictionary_path
    if path is None or path.suffix.lower() != ".csv" or spec.normalized_prefer() == "cdn_only" or (
        spec.cdn_url.strip() and spec.normalized_prefer() == "cdn_then_local"
    ):
        raise ValueError("Serif updates need a local sources.serif_dictionary CSV with local preference.")
    guard_serif_output(config, path)
    return path


def guard_serif_output(config: QuriaConfig, path: Path) -> None:
    path = path.resolve()
    work = config.work_path_for("serif")
    active = [config.active_en_path_for(module) for module in ("serif", "name")]
    out = config.outputs
    protected = (out.manual_subdir, out.global_subdir, out.reimage_subdir, out.refit_subdir,
                 out.recolor_subdir, "Crunchyroll")
    roots = (
        *active,
        *((root / sub).resolve() for root in active if root for sub in protected),
        config.sources.jp_textures.resolved_local_path(config.base_dir),
        config.global_serif_reference_path, config.resolve_path(config.sources.serif_reference_root),
        config.resolve_path(config.sources.global_datamine_root),
        (work / "reports").resolve(), (work / "Staged_Exact_Match").resolve(),
        config.name_overrides_path, config.serif_overrides_path, config.config_path,
    )
    if any(root and path.is_relative_to(root) for root in roots) or any(
        parent.name.casefold() in {"manual", "global", "re_fit", "re_color", "re_image", "crunchyroll"}
        for parent in path.parents
    ):
        raise ProtectedPathError(f"Choose a path outside texture inputs and generated reports: {path}")


class SerifCsv:
    """Keep unknown fields, original header spelling and unrelated rows in their original order."""

    def __init__(self, path: Path):
        self.path = path
        self.original = self._read()
        self.rows: list[dict[str, str]] = []
        self.index: dict[tuple[int, str], dict[str, str]] = {}
        self.columns: dict[str, str] = {}
        if self.original:
            stream = io.StringIO(self.original.decode("utf-8-sig"), newline="")
            reader = csv.DictReader(stream, strict=True)
            fields = reader.fieldnames or []
            self.columns = {field.strip().lower(): field for field in fields}
            if len(self.columns) != len(fields) or "" in self.columns or not (
                {"filename", "unit_id", "jp_text", "jp", "source_text_jp"} & self.columns.keys()
            ):
                raise ValueError(f"Ambiguous or unrecognized Serif CSV header in {path}")
            for row in reader:
                if None in row or None in row.values():
                    raise ValueError(f"Invalid column count at {path}:{reader.line_num}")
                self.rows.append(row)
                name = self.get(row, "filename")
                uid = self.get(row, "unit_id")
                variant = self.get(row, "variant")
                key = _parse_entry_key(name) if name else None
                alt = _parse_entry_key(f"{uid}_{variant or 'base'}") if uid else None
                if (name and not key) or (uid and not alt) or (
                    key and alt and (key[0] != alt[0] or (variant and key != alt))
                ):
                    raise ValueError(f"Inconsistent Serif key at {path}:{reader.line_num}")
                ident = key or alt
                if ident:
                    if ident in self.index:
                        raise ValueError(f"Duplicate Serif key {ident} in {path}")
                    self.index[ident] = row
        for field in MASTER_FIELDS:
            if not any(key in self.columns for key in (field, *_ALIASES.get(field, ()))):
                self.columns[field] = field

    def _read(self) -> bytes | None:
        return self.path.read_bytes() if self.path.exists() else None

    def get(self, row: dict[str, str], field: str) -> str:
        for key in (field, *_ALIASES.get(field, ())):
            if key in self.columns and (value := row.get(self.columns[key], "").strip()):
                return value
        return ""

    def update(self, ident: tuple[int, str], values: dict[str, str], *,
               overwrite_jp: bool = False, overwrite_en: bool = False) -> None:
        if ident not in self.index:
            self.index[ident] = {}
            self.rows.append(self.index[ident])
        row = self.index[ident]
        for field, value in values.items():
            keys = [self.columns[k] for k in (field, *_ALIASES.get(field, ())) if k in self.columns]
            if not self.get(row, field):
                row[keys[0]] = value
            elif field == "status" and value == "EN_READY" and self.get(row, field) == "OCR_DONE_NEEDS_TL":
                row[keys[0]] = value
            elif (overwrite_jp and field in ("jp_text", "jp_source")) or (overwrite_en and field == "en_text"):
                for key in keys:
                    if row.get(key, "").strip():
                        row[key] = value

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = NamedTemporaryFile(mode="w", dir=self.path.parent, encoding="utf-8-sig", newline="", delete=False)
        try:
            with temp:
                writer = csv.DictWriter(temp, fieldnames=list(self.columns.values()))
                writer.writeheader()
                writer.writerows(self.rows)
            if self._read() != self.original:
                raise RuntimeError(f"Dictionary changed during OCR or translation import. Retry with the current {self.path}.")
            os.replace(temp.name, self.path)
        finally:
            Path(temp.name).unlink(missing_ok=True)
