"""Deterministic 4-stage JP->EN character name resolver & VA translator.

Resolution Priority (Character Names):
  1. name_overrides.json (locked fan-TL overrides: JP keys & EN canonical spellings)
  2. Configurable 1_Names.txt (PriconneRe-TL character & suffix dictionary)
  3. Optional fallback unit_names.txt (primary semicolon-delimited alias)
  4. Guardrail: detect any remaining Hiragana/Katakana/Kanji (CJK) and flag as
     UNMAPPED_JP_NAME — never silently render Japanese text onto an English nameplate.

VA Translation:
  - Preserves macron standard (Ō/ō/Ū/ū) via FALLBACK_VA_MAP overlaid by 2_Voice Actress.txt
  - Protects M・A・O / Ｍ・Ａ・Ｏ before splitting on Japanese/ASCII separators
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from quria.core.config import read_packaged_default


PAREN_SUFFIX_RE = re.compile(r"\s*[\(\uFF08]([^\)\uFF09]+)[\)\uFF09]\s*$")
JP_SCRIPT_RE = re.compile(r"[\u3040-\u309F\u30A0-\u30FF\u4E00-\u9FFF\u3400-\u4DBF]")
DUO_SPLIT_RE = re.compile(r"\s*[&＆]\s*")
VA_SPLIT_RE = re.compile(r"\s*[・/／、,&＆]\s*")
VA_PREFIX_RE = re.compile(r"^(?:CV|VA)\s*[:：]\s*", re.IGNORECASE)
MAO_RE = re.compile(r"[MＭ]\s*[・･]\s*[AＡ]\s*[・･]\s*[OＯ]")
MAO_SENTINEL = "__PROTECTED_MAO_TOKEN__"

# Fallback English romanizations for JP voice actresses not yet present in
# 2_Voice Actress.txt so Draft_Rendered/ contains zero untranslated kanji/kana.
FALLBACK_VA_MAP: dict[str, str] = {
    "河瀬茉希": "Maki Kawase",
    "花井美春": "Miharu Hanai",
    "富田美憂": "Miyu Tomita",
    "大久保瑠美": "Rumi Ōkubo",
    "長縄まりあ": "Maria Naganawa",
    "石見舞菜香": "Manaka Iwami",
    "関根明良": "Akira Sekine",
    "立花日菜": "Hina Tachibana",
    "坂本真綾": "Maaya Sakamoto",
    "桑島法子": "Hōko Kuwashima",
    "篠田みなみ": "Minami Shinoda",
    "豊田萌絵": "Moe Toyota",
    "若山詩音": "Shion Wakayama",
    "水橋かおり": "Kaori Mizuhashi",
    "皆川純子": "Junko Minagawa",
    "釘宮理恵": "Rie Kugimiya",
    "ファイルーズあい": "Fairouz Ai",
    "田中理恵": "Rie Tanaka",
}


def contains_japanese_script(text: str) -> bool:
    """Return True if text contains any Hiragana, Katakana, or CJK Kanji character."""
    return bool(JP_SCRIPT_RE.search(text or ""))


def normalize_voice_jp(voice: str) -> str:
    """Normalize Japanese VA string for deterministic parity comparisons."""
    cleaned = VA_PREFIX_RE.sub("", (voice or "").strip())
    return re.sub(r"[\s\u3000]+", "", cleaned).casefold()


def voices_conflict(voice_a: str, voice_b: str) -> bool:
    """Return True when two non-empty voice_jp strings disagree."""
    norm_a = normalize_voice_jp(voice_a)
    norm_b = normalize_voice_jp(voice_b)
    return bool(norm_a and norm_b and norm_a != norm_b)


@dataclass(frozen=True)
class NameResolution:
    """Result of resolving a raw Japanese unit_name into English."""

    en_name: str
    raw_jp: str
    resolved: bool
    source: str  # "override", "1_Names.txt", "unit_names.txt", "passthrough_en", "unmapped"
    unmapped_tokens: tuple[str, ...] = ()


def _normalize_duo_spacing(text: str) -> str:
    """Normalize `A&B` -> `A & B` while keeping non-duo strings intact."""
    if "&" not in text and "＆" not in text:
        return text.strip()
    parts = [p.strip() for p in DUO_SPLIT_RE.split(text) if p.strip()]
    return " & ".join(parts) if len(parts) > 1 else text.strip()


def _normalize_paren_spacing(text: str) -> str:
    """Ensure a single space before parenthetical alt/collab tags: `Maho(Garupan)` -> `Maho (Garupan)`."""
    cleaned = text.strip()
    match = PAREN_SUFFIX_RE.search(cleaned)
    if not match:
        return cleaned
    base = cleaned[: match.start()].strip()
    inner = match.group(1).strip()
    if not base:
        return f"({inner})"
    return f"{base} ({inner})"


def _parse_1_names_text(text: str) -> tuple[dict[str, str], dict[str, str]]:
    """Parse PriconneRe-TL 1_Names.txt into (name_map, suffix_map).

    Safely skips comments, blank lines, XUAT regex rules (sr:/r:/quoted regexes),
    and plain prose notes without an ASCII '=' delimiter.
    """
    name_map: dict[str, str] = {}
    suffix_map: dict[str, str] = {}

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("//", "#", "r:", "sr:", '"', "'")):
            continue
        if "=" not in line:
            continue
        jp_part, en_part = line.split("=", 1)
        jp_key = jp_part.strip()
        en_val = en_part.strip()
        if not jp_key or not en_val:
            continue
        if jp_key.startswith("^") or "$" in jp_key:
            continue

        # Parenthetical suffix entry like `（サマー）= (Summer)`
        if (jp_key.startswith("（") and jp_key.endswith("）")) or (
            jp_key.startswith("(") and jp_key.endswith(")")
        ):
            inner_jp = jp_key[1:-1].strip()
            inner_en = en_val.strip()
            if inner_en.startswith("(") and inner_en.endswith(")"):
                inner_en = inner_en[1:-1].strip()
            if inner_jp and inner_en:
                suffix_map[inner_jp] = inner_en
            continue

        en_norm = _normalize_paren_spacing(_normalize_duo_spacing(en_val))
        name_map[jp_key] = en_norm

    return name_map, suffix_map


def _parse_unit_names_text(text: str) -> dict[str, str]:
    """Parse PriconneRe-TL unit_names.txt (JP=PrimaryEN;alias2;alias3...)."""
    mapping: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("//", "#", "r:", "sr:")):
            continue
        if "=" not in line:
            continue
        jp_part, en_part = line.split("=", 1)
        jp_key = jp_part.strip()
        primary = en_part.split(";", 1)[0].strip()
        if not jp_key or not primary:
            continue
        mapping[jp_key] = _normalize_paren_spacing(_normalize_duo_spacing(primary))
    return mapping


def _load_overrides_payload(overrides_path: Optional[Path]) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """Load default overrides overlaid by user name_overrides.json."""
    default_data = json.loads(read_packaged_default("default_name_overrides.json"))
    jp_to_en: dict[str, str] = dict(default_data.get("jp_to_en", {}))
    en_canonical: dict[str, str] = {
        k.casefold(): v for k, v in (default_data.get("en_canonical", {}) or {}).items()
    }
    jp_suffix_to_en: dict[str, str] = dict(default_data.get("jp_suffix_to_en", {}))

    if overrides_path is not None and overrides_path.is_file():
        raw = json.loads(overrides_path.read_text(encoding="utf-8-sig"))
        if isinstance(raw, dict):
            if any(k in raw for k in ("jp_to_en", "en_canonical", "jp_suffix_to_en")):
                for k, v in (raw.get("jp_to_en") or {}).items():
                    if str(k).strip() and str(v).strip():
                        jp_to_en[str(k).strip()] = str(v).strip()
                for k, v in (raw.get("en_canonical") or {}).items():
                    if str(k).strip() and str(v).strip():
                        en_canonical[str(k).strip().casefold()] = str(v).strip()
                for k, v in (raw.get("jp_suffix_to_en") or {}).items():
                    if str(k).strip() and str(v).strip():
                        jp_suffix_to_en[str(k).strip()] = str(v).strip()
            else:
                # Flat `{key: value}` override file support
                for k, v in raw.items():
                    key = str(k).strip()
                    val = str(v).strip()
                    if not key or key.startswith("_") or not val:
                        continue
                    if contains_japanese_script(key):
                        jp_to_en[key] = val
                    else:
                        en_canonical[key.casefold()] = val

    return jp_to_en, en_canonical, jp_suffix_to_en


def add_jp_override(overrides_path: Path, jp_key: str, en_value: str) -> Path:
    """Persist a new JP->EN character override into name_overrides.json cleanly."""
    target = overrides_path.resolve()
    if target.is_file():
        data: dict[str, Any] = json.loads(target.read_text(encoding="utf-8-sig"))
    else:
        data = json.loads(read_packaged_default("default_name_overrides.json"))
    if not isinstance(data, dict):
        data = {"jp_to_en": {}, "en_canonical": {}, "jp_suffix_to_en": {}}
    if "jp_to_en" not in data or not isinstance(data["jp_to_en"], dict):
        data["jp_to_en"] = {}
    data["jp_to_en"][jp_key.strip()] = en_value.strip()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return target


class NameResolver:
    """Deterministic JP->EN character name resolver and EN spelling canonicalizer."""

    def __init__(
        self,
        overrides_path: Optional[Path] = None,
        names_dict_path: Optional[Path] = None,
        unit_names_path: Optional[Path] = None,
    ) -> None:
        self.jp_overrides, self.en_canonical, self.jp_suffix_overrides = _load_overrides_payload(overrides_path)
        self.names_dict: dict[str, str] = {}
        self.suffix_dict: dict[str, str] = {}
        self.unit_names_fallback: dict[str, str] = {}

        if names_dict_path is not None and names_dict_path.is_file():
            self.names_dict, self.suffix_dict = _parse_1_names_text(
                names_dict_path.read_text(encoding="utf-8-sig")
            )

        if unit_names_path is not None and unit_names_path.is_file():
            self.unit_names_fallback = _parse_unit_names_text(
                unit_names_path.read_text(encoding="utf-8-sig")
            )

    def canonicalize_en(self, name: str) -> str:
        """Apply locked fan spellings to an English character name while retaining alt tags."""
        text = (name or "").strip()
        if not text:
            return text
        if " | " in text:
            return " | ".join(self.canonicalize_en(part) for part in text.split(" | "))
        text = _normalize_paren_spacing(text)
        match = PAREN_SUFFIX_RE.search(text)
        base = text[: match.start()].strip() if match else text
        canonical = self.en_canonical.get(base.casefold())
        if canonical is None:
            # Also check normalized duo spelling
            duo_norm = _normalize_duo_spacing(base)
            canonical = self.en_canonical.get(duo_norm.casefold())
        if canonical is None:
            return text
        return f"{canonical} ({match.group(1).strip()})" if match else canonical

    def _resolve_single_token(self, jp_token: str) -> tuple[Optional[str], str]:
        """Resolve a single base JP name token (no outer parentheses) across tiers 1..3."""
        token = jp_token.strip()
        if not token:
            return None, "unmapped"
        if token in self.jp_overrides:
            return self.canonicalize_en(self.jp_overrides[token]), "override"
        if token in self.names_dict:
            return self.canonicalize_en(self.names_dict[token]), "1_Names.txt"
        if token in self.unit_names_fallback:
            return self.canonicalize_en(self.unit_names_fallback[token]), "unit_names.txt"
        if not contains_japanese_script(token):
            return self.canonicalize_en(token), "passthrough_en"
        return None, "unmapped"

    def _resolve_suffix(self, jp_suffix: str) -> Optional[str]:
        inner = jp_suffix.strip()
        if not inner:
            return None
        if inner in self.jp_suffix_overrides:
            return self.jp_suffix_overrides[inner]
        if inner in self.suffix_dict:
            return self.suffix_dict[inner]
        if inner in self.jp_overrides:
            return self.jp_overrides[inner]
        if inner in self.names_dict:
            return self.names_dict[inner]
        if not contains_japanese_script(inner):
            return inner
        return None

    def resolve_jp_unit_name(self, raw_jp: str) -> NameResolution:
        """Resolve a Japanese unit_name from raw Cygames master.db to English."""
        text = (raw_jp or "").strip()
        if not text:
            return NameResolution(en_name="", raw_jp="", resolved=False, source="unmapped")

        if not contains_japanese_script(text):
            return NameResolution(
                en_name=self.canonicalize_en(text),
                raw_jp=text,
                resolved=True,
                source="passthrough_en",
            )

        # Tier 1 exact full match
        if text in self.jp_overrides:
            en_val = self.canonicalize_en(self.jp_overrides[text])
            if not contains_japanese_script(en_val):
                return NameResolution(en_name=en_val, raw_jp=text, resolved=True, source="override")

        # Separate optional trailing parenthetical suffix: `マホ（ガルパン）` -> base=`マホ`, suffix=`ガルパン`
        match = PAREN_SUFFIX_RE.search(text)
        base_jp = text[: match.start()].strip() if match else text
        suffix_jp = match.group(1).strip() if match else ""

        # Resolve base name (checking duo/trio splits if needed)
        resolved_base: Optional[str] = None
        base_source = "unmapped"
        unmapped_tokens: list[str] = []

        if base_jp in self.jp_overrides:
            resolved_base, base_source = self.canonicalize_en(self.jp_overrides[base_jp]), "override"
        elif base_jp in self.names_dict:
            resolved_base, base_source = self.canonicalize_en(self.names_dict[base_jp]), "1_Names.txt"
        elif "&" in base_jp or "＆" in base_jp:
            parts = [p.strip() for p in DUO_SPLIT_RE.split(base_jp) if p.strip()]
            en_parts: list[str] = []
            sources_used: list[str] = []
            for part in parts:
                part_en, part_src = self._resolve_single_token(part)
                if part_en is None or contains_japanese_script(part_en):
                    unmapped_tokens.append(part)
                else:
                    en_parts.append(part_en)
                    sources_used.append(part_src)
            if not unmapped_tokens and en_parts:
                resolved_base = self.canonicalize_en(" & ".join(en_parts))
                base_source = sources_used[0] if sources_used else "1_Names.txt"
        elif text in self.unit_names_fallback:
            # Exact full unit entry in unit_names.txt (e.g., `ミホ（ガルパン）=Miho(Garupan)`)
            candidate = self.canonicalize_en(self.unit_names_fallback[text])
            if not contains_japanese_script(candidate):
                return NameResolution(
                    en_name=candidate,
                    raw_jp=text,
                    resolved=True,
                    source="unit_names.txt",
                )
        elif base_jp in self.unit_names_fallback:
            resolved_base, base_source = self.canonicalize_en(self.unit_names_fallback[base_jp]), "unit_names.txt"
        else:
            unmapped_tokens.append(base_jp)

        if resolved_base is None or contains_japanese_script(resolved_base):
            tokens = tuple(unmapped_tokens) if unmapped_tokens else (base_jp,)
            return NameResolution(
                en_name="",
                raw_jp=text,
                resolved=False,
                source="unmapped",
                unmapped_tokens=tokens,
            )

        if suffix_jp:
            resolved_suffix = self._resolve_suffix(suffix_jp)
            if resolved_suffix is not None and not contains_japanese_script(resolved_suffix):
                full_en = f"{resolved_base} ({resolved_suffix})"
            else:
                # Preserve parenthetical tag with raw JP suffix ONLY as metadata when
                # base character is resolved, or fallback to full unit_names entry if available.
                if text in self.unit_names_fallback:
                    fb = self.canonicalize_en(self.unit_names_fallback[text])
                    if not contains_japanese_script(fb):
                        return NameResolution(
                            en_name=fb,
                            raw_jp=text,
                            resolved=True,
                            source="unit_names.txt",
                        )
                full_en = f"{resolved_base} ({suffix_jp})"
            return NameResolution(
                en_name=full_en,
                raw_jp=text,
                resolved=True,
                source=base_source,
            )

        return NameResolution(
            en_name=resolved_base,
            raw_jp=text,
            resolved=True,
            source=base_source,
        )


def _parse_va_translation_text(text: str) -> dict[str, str]:
    """Parse JP=EN voice actress mappings from 2_Voice Actress.txt content."""
    mapping: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("//", "#", "r:", "sr:")):
            continue
        if "=" not in line:
            continue
        jp_part, en_part = line.split("=", 1)
        jp_clean = jp_part.strip()
        en_clean = en_part.strip()
        if not jp_clean or not en_clean:
            continue
        mapping[jp_clean] = en_clean
        compact = re.sub(r"[\s\u3000]+", "", jp_clean)
        if compact and compact not in mapping:
            mapping[compact] = en_clean
    return mapping


def load_va_translation_map(va_dict_path: Optional[Path] = None) -> dict[str, str]:
    """Load JP -> EN voice actress table (FALLBACK_VA_MAP overlaid by 2_Voice Actress.txt)."""
    merged: dict[str, str] = {}
    for jp_name, en_name in FALLBACK_VA_MAP.items():
        merged[jp_name] = en_name
        compact = re.sub(r"[\s\u3000]+", "", jp_name)
        if compact:
            merged[compact] = en_name

    if va_dict_path is not None and va_dict_path.is_file():
        merged.update(_parse_va_translation_text(va_dict_path.read_text(encoding="utf-8-sig")))
    return merged


def normalize_va_delimiters(voice_en: str) -> str:
    """Format a translated multi-VA list consistently as A & B / A, B & C."""
    protected = MAO_RE.sub(MAO_SENTINEL, (voice_en or "").strip())
    parts = [part.strip() for part in re.split(r"\s*(?:,|&)\s*", protected) if part.strip()]
    parts = [part.replace(MAO_SENTINEL, "M・A・O") for part in parts]
    if len(parts) < 2:
        return parts[0] if parts else ""
    if len(parts) == 2:
        return f"{parts[0]} & {parts[1]}"
    return ", ".join(parts[:-1]) + f" & {parts[-1]}"


def translate_va_name(voice_jp: str, va_map: dict[str, str]) -> str:
    """Translate single or multi-VA Japanese voice credits while protecting M・A・O."""
    raw = VA_PREFIX_RE.sub("", (voice_jp or "").strip()).strip()
    if not raw or raw in {"-", "—", "―", "?", "???", "？？？", "なし", "不明"}:
        return ""

    # Protect M・A・O / Ｍ・Ａ・Ｏ before checking maps or splitting on '・'.
    protected = MAO_RE.sub(MAO_SENTINEL, raw)
    if protected == MAO_SENTINEL:
        return "M・A・O"

    if raw in va_map:
        return normalize_va_delimiters(va_map[raw])
    compact_full = re.sub(r"[\s\u3000]+", "", raw)
    if compact_full in va_map:
        return normalize_va_delimiters(va_map[compact_full])

    parts = [p.strip() for p in VA_SPLIT_RE.split(protected) if p.strip()]
    if not parts:
        return ""

    translated: list[str] = []
    for part in parts:
        if part == MAO_SENTINEL:
            translated.append("M・A・O")
            continue
        restored = part.replace(MAO_SENTINEL, "M・A・O")
        if restored in va_map:
            translated.append(va_map[restored])
            continue
        compact = re.sub(r"[\s\u3000]+", "", restored)
        if compact in va_map:
            translated.append(va_map[compact])
            continue
        translated.append(restored)

    if len(translated) == 1:
        return translated[0]
    if len(translated) == 2:
        return f"{translated[0]} & {translated[1]}"
    return ", ".join(translated[:-1]) + f" & {translated[-1]}"
