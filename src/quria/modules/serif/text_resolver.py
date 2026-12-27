"""Deterministic Serif JP->EN text resolver and UNMAPPED_TEXT guardrail.

Resolution Priority (strict provenance — never substitutes catch_copy or unit_comments):
  1. `serif_overrides.json` (keyed by `(unit_id, variant)` / filename, or `jp_to_en` map)
  2. Optional `serif_dictionary` (`.csv` / `.tsv` / `.json` / `.txt` — including filled-in
     `reports/unmapped_serifs.csv` exported by Quria)
  3. Optional `Text/Character/*.txt` `JP=EN` lookup ONLY when a JP serif transcription is
     known from Tier 1 or Tier 2 (normalizing literal `\\n` vs raw newlines and whitespace)
  4. Guardrail: any missing EN text or EN text still containing Japanese script
     (Hiragana/Katakana/Kanji) resolves as `UNMAPPED_TEXT` — never rendered.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from quria.core.name_resolver import contains_japanese_script
from quria.modules.serif.assets import (
    format_variant_key,
    parse_serif_filename,
    serif_override_key,
)

_KEY_ID_VAR_RE = re.compile(r"^(\d{4,8})(?:_(base|\d{1,2}))?$", re.IGNORECASE)
_SKIP_CHAR_TXT_PREFIXES = ("1_", "2_", "3_", "4_", "5_", "6_", "_")


@dataclass(frozen=True)
class SerifTextResolution:
    """Result of resolving EN serif text for a single `(unit_id, variant)` texture."""

    en_text: str
    jp_text: str
    resolved: bool
    source: str  # "serif_override", "serif_dictionary", "character_txt", "unmapped"
    reason: str = ""


def normalize_multiline_text(text: str) -> str:
    """Normalize line breaks (`\\n`, CRLF, CR) and trim outer whitespace on each line."""
    raw = (text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\\n", "\n")
    lines = [line.strip() for line in raw.split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def _jp_match_keys(jp_text: str) -> tuple[str, str]:
    """Return (newline-normalized key, collapsed-whitespace key) for resilient JP matching."""
    norm = normalize_multiline_text(jp_text)
    if not norm:
        return "", ""
    # Normalize runs of spaces/fullwidth spaces on each line
    line_norm = "\n".join(re.sub(r"[ \t\u3000]+", " ", ln).strip() for ln in norm.split("\n"))
    collapsed = re.sub(r"[\s\u3000]+", "", norm)
    return line_norm, collapsed


def _parse_entry_key(raw_key: str) -> Optional[tuple[int, str]]:
    """Parse a serif key from filename (`chara_serif_100101_03.png`) or `100101[_03|_base]`."""
    cleaned = (raw_key or "").strip()
    if not cleaned:
        return None
    if cleaned.lower().startswith("chara_serif_"):
        fname = cleaned if cleaned.lower().endswith(".png") else f"{cleaned}.png"
        parsed = parse_serif_filename(fname)
        if parsed is not None:
            return (parsed[0], format_variant_key(parsed[1]))
        return None
    match = _KEY_ID_VAR_RE.match(cleaned)
    if not match:
        return None
    uid = int(match.group(1))
    raw_var = match.group(2)
    if raw_var is None or raw_var.lower() == "base":
        return (uid, "base")
    return (uid, format_variant_key(int(raw_var)))


def _parse_json_serif_payload(
    raw: Any,
) -> tuple[dict[tuple[int, str], tuple[str, str]], dict[str, str]]:
    """Parse JSON serif override/dictionary payload into (key_entries, jp_to_en)."""
    entries: dict[tuple[int, str], tuple[str, str]] = {}
    jp_to_en: dict[str, str] = {}
    if not isinstance(raw, dict):
        return entries, jp_to_en

    def _ingest_entry_map(mapping: dict[str, Any]) -> None:
        for k, v in mapping.items():
            key_str = str(k).strip()
            if not key_str or key_str.startswith("_"):
                continue
            parsed_key = _parse_entry_key(key_str)
            if parsed_key is None:
                continue
            if isinstance(v, str):
                en_val = normalize_multiline_text(v)
                jp_val = ""
            elif isinstance(v, dict):
                en_val = normalize_multiline_text(str(v.get("en") or v.get("en_text") or ""))
                jp_val = normalize_multiline_text(str(v.get("jp") or v.get("jp_text") or ""))
            else:
                continue
            if en_val or jp_val:
                entries[parsed_key] = (en_val, jp_val)

    if any(section in raw for section in ("entries", "jp_to_en")):
        if isinstance(raw.get("entries"), dict):
            _ingest_entry_map(raw["entries"])
        if isinstance(raw.get("jp_to_en"), dict):
            for jp_k, en_v in raw["jp_to_en"].items():
                jp_n = normalize_multiline_text(str(jp_k))
                en_n = normalize_multiline_text(str(en_v))
                if jp_n and en_n:
                    for mk in _jp_match_keys(jp_n):
                        if mk:
                            jp_to_en[mk] = en_n
    else:
        # Flat dict: key may be `100101_03` / `chara_serif_...` OR a raw JP serif string
        for k, v in raw.items():
            key_str = str(k).strip()
            if not key_str or key_str.startswith("_"):
                continue
            parsed_key = _parse_entry_key(key_str)
            if parsed_key is not None:
                _ingest_entry_map({key_str: v})
            elif isinstance(v, str):
                jp_n = normalize_multiline_text(key_str)
                en_n = normalize_multiline_text(v)
                if jp_n and en_n:
                    for mk in _jp_match_keys(jp_n):
                        if mk:
                            jp_to_en[mk] = en_n

    return entries, jp_to_en


def _parse_csv_serif_dictionary(
    path: Path,
    *,
    delimiter: str = ",",
) -> tuple[dict[tuple[int, str], tuple[str, str]], dict[str, str]]:
    """Parse CSV/TSV serif dictionary (directly compatible with `reports/unmapped_serifs.csv`)."""
    entries: dict[tuple[int, str], tuple[str, str]] = {}
    jp_to_en: dict[str, str] = {}

    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=delimiter)
        for row in reader:
            if not row:
                continue
            norm_row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
            ident: Optional[tuple[int, str]] = None
            fname = norm_row.get("filename") or ""
            if fname:
                ident = _parse_entry_key(fname)
            if ident is None and norm_row.get("unit_id"):
                uid_raw = norm_row["unit_id"]
                var_raw = norm_row.get("variant") or "base"
                if uid_raw.isdigit():
                    ident = _parse_entry_key(f"{uid_raw}_{var_raw}")

            jp_val = normalize_multiline_text(norm_row.get("jp_text") or norm_row.get("source_text_jp") or norm_row.get("jp") or "")
            en_val = normalize_multiline_text(norm_row.get("en_text") or norm_row.get("target_text_en") or norm_row.get("en") or "")

            if ident is not None and (en_val or jp_val):
                entries[ident] = (en_val, jp_val)
            if jp_val and en_val:
                for mk in _jp_match_keys(jp_val):
                    if mk:
                        jp_to_en[mk] = en_val

    return entries, jp_to_en


def _parse_txt_serif_dictionary(
    text: str,
) -> tuple[dict[tuple[int, str], tuple[str, str]], dict[str, str]]:
    """Parse `key=EN`, `key\\tJP\\tEN`, or `JP=EN` text serif dictionary."""
    entries: dict[tuple[int, str], tuple[str, str]] = {}
    jp_to_en: dict[str, str] = {}

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("//", "#", "r:", "sr:")):
            continue
        if "\t" in line and "=" not in line.split("\t", 1)[0]:
            parts = [p.strip() for p in line.split("\t")]
            ident = _parse_entry_key(parts[0])
            if ident is not None and len(parts) >= 2:
                if len(parts) >= 3:
                    jp_val = normalize_multiline_text(parts[1])
                    en_val = normalize_multiline_text(parts[2])
                else:
                    jp_val = ""
                    en_val = normalize_multiline_text(parts[1])
                if en_val or jp_val:
                    entries[ident] = (en_val, jp_val)
                if jp_val and en_val:
                    for mk in _jp_match_keys(jp_val):
                        if mk:
                            jp_to_en[mk] = en_val
                continue
        if "=" not in line:
            continue
        left, right = line.split("=", 1)
        left_s = left.strip()
        right_s = normalize_multiline_text(right)
        if not left_s or not right_s:
            continue
        ident = _parse_entry_key(left_s)
        if ident is not None:
            entries[ident] = (right_s, "")
        else:
            jp_n = normalize_multiline_text(left_s)
            for mk in _jp_match_keys(jp_n):
                if mk:
                    jp_to_en[mk] = right_s

    return entries, jp_to_en


def load_character_txt_translations(char_text_dir: Optional[Path]) -> dict[str, str]:
    """Load `JP=EN` dialogue lines from `Text/Character/*.txt` with normalized newline keys."""
    mapping: dict[str, str] = {}
    if char_text_dir is None or not char_text_dir.is_dir():
        return mapping

    for txt_path in sorted(char_text_dir.glob("*.txt")):
        if txt_path.name.startswith(_SKIP_CHAR_TXT_PREFIXES):
            continue
        try:
            content = txt_path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        for raw_line in content.splitlines():
            line = raw_line.strip()
            if not line or line.startswith(("//", "#", "r:", "sr:", "##")):
                continue
            if "=" not in line:
                continue
            jp_part, en_part = line.split("=", 1)
            jp_norm = normalize_multiline_text(jp_part)
            en_norm = normalize_multiline_text(en_part)
            if not jp_norm or not en_norm:
                continue
            if contains_japanese_script(en_norm):
                continue
            for mk in _jp_match_keys(jp_norm):
                if mk and mk not in mapping:
                    mapping[mk] = en_norm
    return mapping


def add_serif_override(
    overrides_path: Path,
    unit_id: int,
    variant: str,
    en_text: str,
    jp_text: str = "",
) -> Path:
    """Persist an EN (and optional JP) serif override into `serif_overrides.json`."""
    target = overrides_path.resolve()
    if target.is_file():
        data: dict[str, Any] = json.loads(target.read_text(encoding="utf-8-sig"))
    else:
        data = {"entries": {}, "jp_to_en": {}}
    if not isinstance(data, dict):
        data = {"entries": {}, "jp_to_en": {}}
    if "entries" not in data or not isinstance(data["entries"], dict):
        data["entries"] = {}
    if "jp_to_en" not in data or not isinstance(data["jp_to_en"], dict):
        data["jp_to_en"] = {}

    norm_var = "base" if (not variant or variant.lower() == "base") else format_variant_key(int(variant))
    key = serif_override_key(int(unit_id), norm_var)
    en_clean = normalize_multiline_text(en_text)
    jp_clean = normalize_multiline_text(jp_text)

    if jp_clean:
        data["entries"][key] = {"jp": jp_clean, "en": en_clean}
        if en_clean:
            data["jp_to_en"][jp_clean] = en_clean
    else:
        existing = data["entries"].get(key)
        if isinstance(existing, dict) and existing.get("jp"):
            data["entries"][key] = {"jp": str(existing["jp"]), "en": en_clean}
        else:
            data["entries"][key] = {"en": en_clean}

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return target


class SerifTextResolver:
    """Deterministic Serif text resolver with strict UNMAPPED_TEXT guardrail."""

    def __init__(
        self,
        *,
        overrides_path: Optional[Path] = None,
        dictionary_path: Optional[Path] = None,
        character_text_dir: Optional[Path] = None,
    ) -> None:
        self.override_entries: dict[tuple[int, str], tuple[str, str]] = {}
        self.override_jp_to_en: dict[str, str] = {}
        self.dict_entries: dict[tuple[int, str], tuple[str, str]] = {}
        self.dict_jp_to_en: dict[str, str] = {}
        self.char_txt_map: dict[str, str] = {}

        if overrides_path is not None and overrides_path.is_file():
            raw = json.loads(overrides_path.read_text(encoding="utf-8-sig"))
            self.override_entries, self.override_jp_to_en = _parse_json_serif_payload(raw)

        if dictionary_path is not None and dictionary_path.is_file():
            suffix = dictionary_path.suffix.lower()
            if suffix == ".json":
                raw = json.loads(dictionary_path.read_text(encoding="utf-8-sig"))
                self.dict_entries, self.dict_jp_to_en = _parse_json_serif_payload(raw)
            elif suffix == ".csv":
                self.dict_entries, self.dict_jp_to_en = _parse_csv_serif_dictionary(dictionary_path, delimiter=",")
            elif suffix == ".tsv":
                self.dict_entries, self.dict_jp_to_en = _parse_csv_serif_dictionary(dictionary_path, delimiter="\t")
            else:
                self.dict_entries, self.dict_jp_to_en = _parse_txt_serif_dictionary(
                    dictionary_path.read_text(encoding="utf-8-sig")
                )

        if character_text_dir is not None and character_text_dir.is_dir():
            self.char_txt_map = load_character_txt_translations(character_text_dir)

    def _lookup_jp_in_map(self, jp_text: str, mapping: dict[str, str]) -> Optional[str]:
        if not jp_text or not mapping:
            return None
        for mk in _jp_match_keys(jp_text):
            if mk and mk in mapping:
                return mapping[mk]
        return None

    def resolve(self, unit_id: int, variant: str) -> SerifTextResolution:
        """Resolve EN serif text for `(unit_id, variant)` without ever faking from catch_copy."""
        ident = (int(unit_id), variant)
        known_jp = ""

        # Tier 1: serif_overrides.json exact key
        ovr = self.override_entries.get(ident)
        if ovr is not None:
            en_val, jp_val = ovr
            if jp_val:
                known_jp = jp_val
            if en_val:
                if contains_japanese_script(en_val):
                    return SerifTextResolution(
                        en_text="",
                        jp_text=known_jp or en_val,
                        resolved=False,
                        source="unmapped",
                        reason="Override EN text still contains raw Japanese script (blocked by guardrail).",
                    )
                return SerifTextResolution(
                    en_text=en_val,
                    jp_text=known_jp,
                    resolved=True,
                    source="serif_override",
                    reason="Resolved from serif_overrides.json.",
                )

        # Tier 2: serif_dictionary exact key
        dic = self.dict_entries.get(ident)
        if dic is not None:
            en_val, jp_val = dic
            if jp_val and not known_jp:
                known_jp = jp_val
            if en_val:
                if contains_japanese_script(en_val):
                    return SerifTextResolution(
                        en_text="",
                        jp_text=known_jp or en_val,
                        resolved=False,
                        source="unmapped",
                        reason="Dictionary EN text still contains raw Japanese script (blocked by guardrail).",
                    )
                return SerifTextResolution(
                    en_text=en_val,
                    jp_text=known_jp,
                    resolved=True,
                    source="serif_dictionary",
                    reason="Resolved from serif_dictionary.",
                )

        return self.resolve_transcription(known_jp)

    def resolve_transcription(self, known_jp: str) -> SerifTextResolution:
        """Look up a new transcription without substituting an old unit-specific translation."""
        if known_jp:
            for src_name, mapping in (
                ("serif_override", self.override_jp_to_en),
                ("serif_dictionary", self.dict_jp_to_en),
                ("character_txt", self.char_txt_map),
            ):
                hit = self._lookup_jp_in_map(known_jp, mapping)
                if hit and not contains_japanese_script(hit):
                    return SerifTextResolution(
                        en_text=hit,
                        jp_text=known_jp,
                        resolved=True,
                        source=src_name,
                        reason=f"Resolved JP serif transcription via {src_name}.",
                    )

        return SerifTextResolution(
            en_text="",
            jp_text=known_jp,
            resolved=False,
            source="unmapped",
            reason=(
                "No EN serif translation mapped for this (unit_id, variant). "
                "Add to serif_overrides.json or fill reports/unmapped_serifs.csv."
            ),
        )
