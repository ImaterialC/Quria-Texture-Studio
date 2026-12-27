"""Schema-adaptive read-only SQLite master.db loader.

Supports both:
  1. Modified reference DBs (e.g. Kyouka-Reference) with English `unit_name` + `unit_name_jp`
  2. Raw Cygames JP CDN `master.db` with Japanese-only `unit_name` and optional columns

Defensively probes `PRAGMA table_info(unit_data)` and `PRAGMA table_info(unit_profile)`
for every optional column (`unit_name_jp`, `original_unit_id`, `kana`, `is_collab`,
`voice`, `catch_copy`) so raw Cygames DBs never fail with `OperationalError`.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from quria.core.name_resolver import (
    NameResolver,
    PAREN_SUFFIX_RE,
    contains_japanese_script,
    normalize_voice_jp,
)


STYLE_PINK = "PINK"
STYLE_GOLDEN = "GOLDEN"
STYLE_UNKNOWN = "UNKNOWN"
STYLE_MIXED = "MIXED"

SCHEMA_MODIFIED_EN_JP = "MODIFIED_EN_JP"
SCHEMA_RAW_CYGAMES_JP = "RAW_CYGAMES_JP"


@dataclass(frozen=True)
class DatabaseSchemaInfo:
    """Detected schema properties of a master.db file."""

    schema_kind: str  # MODIFIED_EN_JP or RAW_CYGAMES_JP
    unit_data_columns: frozenset[str]
    unit_profile_columns: frozenset[str]
    has_unit_name_jp: bool
    has_original_unit_id: bool
    has_kana: bool
    has_voice: bool
    has_catch_copy: bool


@dataclass(frozen=True)
class UnitRecord:
    """Resolved metadata for a single 4-digit chara_name texture ID."""

    texture_id: int
    unit_ids: tuple[int, ...]
    original_unit_ids: tuple[int, ...]
    unit_name: str
    unit_name_jp: str
    rarity: Optional[int]
    target_style: str
    base_character: str
    character_key: str
    folder_name: str
    is_collab: bool
    is_duo: bool
    mapping_status: str  # MAPPED, AMBIGUOUS_METADATA, UNMAPPED_JP_NAME
    profile_status: str
    profile_mismatches: tuple[str, ...] = ()
    voice_jp: str = ""
    is_homonym: bool = False
    kana: str = ""
    catch_copy: str = ""
    name_source: str = ""
    unmapped_tokens: tuple[str, ...] = ()


def source_lock(path: Path, *, shared: bool = False, scope: str = "db"):
    """OS-owned leases across Quria processes. Keep lock files outside source trees."""
    key = hashlib.sha256(os.fsencode(os.path.normcase(path.resolve()))).hexdigest()
    lock = Path(tempfile.gettempdir()) / f"quria-{scope}-{key}.lock"
    try:
        if os.name == "nt":
            import _winapi
            import msvcrt

            # GENERIC_READ, FILE_SHARE_READ for readers only, OPEN_ALWAYS.
            handle = _winapi.CreateFile(str(lock), 0x80000000, 1 if shared else 0, 0, 4, 0, 0)
            return os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY), "rb")
        import fcntl

        lease = lock.open("a+b")
        try:
            mode = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
            fcntl.flock(lease, mode | fcntl.LOCK_NB)
        except BaseException:
            lease.close()
            raise
        return lease
    except OSError as exc:
        raise OSError(f"Cannot lock {path}. Check active Quria jobs and temp permissions. {exc}") from exc


class _Reader(sqlite3.Connection):
    def close(self) -> None:
        super().close()
        self.lease.close()


def open_sqlite_readonly(db_path: Path) -> sqlite3.Connection:
    """Keep the reader lease until SQLite closes, including both Name and Serif."""
    resolved = db_path.resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"SQLite database not found: {resolved}")
    base_uri = resolved.as_uri()
    lease = source_lock(resolved, shared=True)
    try:
        try:
            conn = sqlite3.connect(f"{base_uri}?mode=ro&immutable=1", uri=True, factory=_Reader)
        except sqlite3.OperationalError:
            conn = sqlite3.connect(f"{base_uri}?mode=ro", uri=True, factory=_Reader)
        conn.lease = lease
        conn.row_factory = sqlite3.Row
        return conn
    except BaseException:
        lease.close()
        raise


def detect_db_schema(conn: sqlite3.Connection) -> DatabaseSchemaInfo:
    """Inspect PRAGMA table_info for unit_data and unit_profile defensively."""
    tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    if "unit_data" not in tables:
        raise RuntimeError("SQLite database is missing required table: unit_data")

    unit_cols = frozenset(row[1] for row in conn.execute("PRAGMA table_info(unit_data)"))
    required_unit_cols = {"unit_id", "rarity", "unit_name"}
    missing = required_unit_cols - unit_cols
    if missing:
        raise RuntimeError(f"unit_data is missing required columns: {sorted(missing)}")

    prof_cols: frozenset[str] = frozenset()
    if "unit_profile" in tables:
        prof_cols = frozenset(row[1] for row in conn.execute("PRAGMA table_info(unit_profile)"))

    has_jp_col = "unit_name_jp" in unit_cols
    if has_jp_col:
        # Even if unit_name_jp exists, verify whether unit_name holds EN or raw JP
        sample_rows = conn.execute(
            "SELECT unit_name FROM unit_data WHERE unit_name IS NOT NULL AND unit_name != '' LIMIT 25"
        ).fetchall()
        jp_count = sum(1 for r in sample_rows if contains_japanese_script(str(r["unit_name"])))
        schema_kind = (
            SCHEMA_RAW_CYGAMES_JP
            if sample_rows and (jp_count / len(sample_rows)) > 0.6
            else SCHEMA_MODIFIED_EN_JP
        )
    else:
        schema_kind = SCHEMA_RAW_CYGAMES_JP

    return DatabaseSchemaInfo(
        schema_kind=schema_kind,
        unit_data_columns=unit_cols,
        unit_profile_columns=prof_cols,
        has_unit_name_jp=has_jp_col,
        has_original_unit_id="original_unit_id" in unit_cols,
        has_kana="kana" in unit_cols,
        has_voice="voice" in prof_cols,
        has_catch_copy="catch_copy" in prof_cols,
    )


def has_duo_marker(name: str) -> bool:
    """Return whether a unit name explicitly joins multiple characters."""
    return "&" in name or "\uFF06" in name


IdentityResolverFn = Callable[
    [str, int, set[str], dict[str, str], bool, str],
    tuple[str, str, str, bool, bool],
]


def detect_known_collab_names(
    db_path: Path,
    collab_texture_ids: set[int],
    resolver: NameResolver,
) -> set[str]:
    """Resolve English character names for IDs already grouped inside [Colab]."""
    if not collab_texture_ids:
        return set()
    conn = open_sqlite_readonly(db_path)
    names: set[str] = set()
    try:
        schema = detect_db_schema(conn)
        rows = conn.execute("SELECT unit_id, unit_name FROM unit_data").fetchall()
        for row in rows:
            tex_id = int(row["unit_id"]) // 100
            if tex_id not in collab_texture_ids or not row["unit_name"]:
                continue
            raw = str(row["unit_name"]).strip()
            if schema.schema_kind == SCHEMA_RAW_CYGAMES_JP or contains_japanese_script(raw):
                res = resolver.resolve_jp_unit_name(raw)
                if res.resolved and res.en_name:
                    names.add(res.en_name.casefold())
            else:
                names.add(resolver.canonicalize_en(raw).casefold())
    finally:
        conn.close()
    return names


def load_master_db(
    db_path: Path,
    resolver: NameResolver,
    known_collab_names: set[str],
    preferred_folder_map: dict[str, str],
    identity_fn: IdentityResolverFn,
) -> tuple[dict[int, UnitRecord], list[dict[str, Any]], DatabaseSchemaInfo]:
    """Load unit_data + unit_profile metadata across modified and raw Cygames schemas.

    Performs:
      - Defensive PRAGMA table_info column probing for all optional columns
      - Deterministic 4-tier JP->EN resolution when reading raw Cygames JP CDN master.db
      - Unmapped CJK guardrail (`mapping_status = "UNMAPPED_JP_NAME"`)
      - Automatic voice-driven homonym isolation (`1393 Maho (Garupan)` vs `1010 Maho`)
    """
    conn = open_sqlite_readonly(db_path)
    try:
        schema = detect_db_schema(conn)
        select_cols = [
            "unit_id",
            "rarity",
            "unit_name",
            "unit_name_jp" if schema.has_unit_name_jp else "'' AS unit_name_jp",
            "original_unit_id" if schema.has_original_unit_id else "NULL AS original_unit_id",
            "kana" if schema.has_kana else "'' AS kana",
        ]
        unit_rows = conn.execute(f"SELECT {', '.join(select_cols)} FROM unit_data").fetchall()

        profile_by_unit: dict[int, sqlite3.Row] = {}
        if schema.unit_profile_columns and {"unit_id", "unit_name"}.issubset(schema.unit_profile_columns):
            prof_cols = [
                "unit_id",
                "unit_name",
                "unit_name_jp" if "unit_name_jp" in schema.unit_profile_columns else "'' AS unit_name_jp",
                "voice" if schema.has_voice else "'' AS voice",
                "catch_copy" if schema.has_catch_copy else "'' AS catch_copy",
            ]
            for prow in conn.execute(f"SELECT {', '.join(prof_cols)} FROM unit_profile").fetchall():
                profile_by_unit[int(prow["unit_id"])] = prow
    finally:
        conn.close()

    by_texture: dict[int, list[sqlite3.Row]] = defaultdict(list)
    for row in unit_rows:
        uid = int(row["unit_id"])
        by_texture[uid // 100].append(row)

    prelim: list[dict[str, Any]] = []
    all_profile_mismatches: list[dict[str, Any]] = []
    base_voices_by_stripped: dict[str, set[str]] = defaultdict(set)
    all_voices_by_stripped: dict[str, set[str]] = defaultdict(set)

    for texture_id, candidates in sorted(by_texture.items()):
        unit_ids = tuple(sorted({int(r["unit_id"]) for r in candidates}))
        orig_ids = tuple(
            sorted({int(r["original_unit_id"]) for r in candidates if r["original_unit_id"]})
        )
        kanas = sorted({str(r["kana"] or "").strip() for r in candidates if r["kana"]})
        rarities = sorted({int(r["rarity"]) for r in candidates if r["rarity"] is not None})

        en_names_set: set[str] = set()
        jp_names_set: set[str] = set()
        unmapped_tokens_set: set[str] = set()
        sources_used: set[str] = set()
        any_unmapped = False

        for row in candidates:
            raw_unit_name = str(row["unit_name"] or "").strip()
            raw_jp_col = str(row["unit_name_jp"] or "").strip()

            if schema.schema_kind == SCHEMA_RAW_CYGAMES_JP or (
                not raw_jp_col and contains_japanese_script(raw_unit_name)
            ):
                jp_val = raw_jp_col or raw_unit_name
                if jp_val:
                    jp_names_set.add(jp_val)
                res = resolver.resolve_jp_unit_name(jp_val)
                if res.resolved and res.en_name:
                    en_names_set.add(res.en_name)
                    sources_used.add(res.source)
                else:
                    any_unmapped = True
                    unmapped_tokens_set.update(res.unmapped_tokens or (jp_val,))
            else:
                if raw_jp_col:
                    jp_names_set.add(raw_jp_col)
                if raw_unit_name:
                    en_val = resolver.canonicalize_en(raw_unit_name)
                    if contains_japanese_script(en_val):
                        res = resolver.resolve_jp_unit_name(en_val)
                        if res.resolved and res.en_name:
                            en_names_set.add(res.en_name)
                            sources_used.add(res.source)
                        else:
                            any_unmapped = True
                            unmapped_tokens_set.update(res.unmapped_tokens or (en_val,))
                    else:
                        en_names_set.add(en_val)
                        sources_used.add("db_en")

        names = sorted(en_names_set)
        jp_names = sorted(jp_names_set)

        mismatches_for_tex: list[str] = []
        matched_profiles = 0
        voices: list[str] = []
        catch_copies: list[str] = []
        for row in candidates:
            uid = int(row["unit_id"])
            prof = profile_by_unit.get(uid)
            if prof is not None:
                matched_profiles += 1
                voice_val = str(prof["voice"] or "").strip()
                if voice_val and voice_val not in voices:
                    voices.append(voice_val)
                cc_val = str(prof["catch_copy"] or "").strip()
                if cc_val and cc_val not in catch_copies:
                    catch_copies.append(cc_val)
                en_diff = str(prof["unit_name"] or "").strip() != str(row["unit_name"] or "").strip()
                jp_diff = (
                    bool(row["unit_name_jp"])
                    and bool(prof["unit_name_jp"])
                    and str(prof["unit_name_jp"]).strip() != str(row["unit_name_jp"]).strip()
                )
                if en_diff or jp_diff:
                    desc = (
                        f"unit {uid}: unit_data=({row['unit_name']} / {row['unit_name_jp']}) "
                        f"vs unit_profile=({prof['unit_name']} / {prof['unit_name_jp']})"
                    )
                    mismatches_for_tex.append(desc)
                    all_profile_mismatches.append(
                        {
                            "texture_id": texture_id,
                            "unit_id": uid,
                            "unit_name": str(row["unit_name"] or ""),
                            "profile_unit_name": str(prof["unit_name"] or ""),
                            "unit_name_jp": str(row["unit_name_jp"] or ""),
                            "profile_unit_name_jp": str(prof["unit_name_jp"] or ""),
                        }
                    )

        if any_unmapped and not names:
            mapping_status = "UNMAPPED_JP_NAME"
            unit_name = ""
            unit_name_jp = jp_names[0] if len(jp_names) == 1 else " | ".join(jp_names)
            rarity = rarities[0] if len(rarities) == 1 else None
            if rarity in (1, 2):
                target_style = STYLE_PINK
            elif rarity == 3:
                target_style = STYLE_GOLDEN
            else:
                target_style = STYLE_UNKNOWN
        elif len(names) == 1 and len(rarities) == 1:
            mapping_status = "MAPPED"
            unit_name = names[0]
            unit_name_jp = jp_names[0] if len(jp_names) == 1 else " | ".join(jp_names)
            rarity = rarities[0]
            if rarity in (1, 2):
                target_style = STYLE_PINK
            elif rarity == 3:
                target_style = STYLE_GOLDEN
            else:
                target_style = f"UNSUPPORTED_RARITY_{rarity}"
        else:
            mapping_status = "AMBIGUOUS_METADATA"
            unit_name = names[0] if len(names) == 1 else " | ".join(names)
            unit_name_jp = jp_names[0] if len(jp_names) == 1 else " | ".join(jp_names)
            rarity = rarities[0] if len(rarities) == 1 else None
            target_style = STYLE_UNKNOWN

        if not profile_by_unit:
            profile_status = "PROFILE_TABLE_ABSENT"
        elif matched_profiles == len(unit_ids):
            profile_status = "PROFILE_MISMATCH" if mismatches_for_tex else "PROFILE_MATCHED"
        elif matched_profiles > 0:
            profile_status = "PROFILE_PARTIAL"
        else:
            profile_status = "PROFILE_MISSING"

        voice_jp = voices[0] if voices else ""
        norm_voice = normalize_voice_jp(voice_jp)
        is_duo = has_duo_marker(unit_name) or any(has_duo_marker(n) for n in jp_names)
        has_paren = bool(PAREN_SUFFIX_RE.search(unit_name))
        stripped_key = PAREN_SUFFIX_RE.sub("", unit_name).strip().casefold()

        if mapping_status == "MAPPED" and not is_duo and stripped_key and norm_voice:
            all_voices_by_stripped[stripped_key].add(norm_voice)
            if not has_paren:
                base_voices_by_stripped[stripped_key].add(norm_voice)

        prelim.append(
            {
                "texture_id": texture_id,
                "unit_ids": unit_ids,
                "orig_ids": orig_ids,
                "unit_name": unit_name,
                "unit_name_jp": unit_name_jp,
                "rarity": rarity,
                "target_style": target_style,
                "mapping_status": mapping_status,
                "profile_status": profile_status,
                "profile_mismatches": tuple(mismatches_for_tex),
                "voice_jp": voice_jp,
                "norm_voice": norm_voice,
                "is_duo": is_duo,
                "has_paren": has_paren,
                "stripped_key": stripped_key,
                "kana": kanas[0] if kanas else "",
                "catch_copy": catch_copies[0] if catch_copies else "",
                "name_source": ",".join(sorted(sources_used)),
                "unmapped_tokens": tuple(sorted(unmapped_tokens_set)),
            }
        )

    records: dict[int, UnitRecord] = {}
    for item in prelim:
        texture_id = item["texture_id"]
        stripped_key = item["stripped_key"]
        norm_voice = item["norm_voice"]
        force_homonym = False

        if (
            item["mapping_status"] == "MAPPED"
            and item["has_paren"]
            and not item["is_duo"]
            and stripped_key
            and norm_voice
        ):
            base_voices = base_voices_by_stripped.get(stripped_key, set())
            all_voices = all_voices_by_stripped.get(stripped_key, set())
            if base_voices:
                if norm_voice not in base_voices:
                    force_homonym = True
            elif len(all_voices) > 1:
                force_homonym = True

        if item["mapping_status"] == "UNMAPPED_JP_NAME":
            base_char, char_key, folder_name, is_collab, is_duo = (
                "",
                f"unmapped::{texture_id}",
                "Unmapped",
                False,
                item["is_duo"],
            )
        else:
            base_char, char_key, folder_name, is_collab, is_duo = identity_fn(
                item["unit_name"],
                texture_id,
                known_collab_names,
                preferred_folder_map,
                force_homonym,
                item["unit_name_jp"],
            )

        records[texture_id] = UnitRecord(
            texture_id=texture_id,
            unit_ids=item["unit_ids"],
            original_unit_ids=item["orig_ids"],
            unit_name=item["unit_name"],
            unit_name_jp=item["unit_name_jp"],
            rarity=item["rarity"],
            target_style=item["target_style"],
            base_character=base_char,
            character_key=char_key,
            folder_name=folder_name,
            is_collab=is_collab,
            is_duo=is_duo,
            mapping_status=item["mapping_status"],
            profile_status=item["profile_status"],
            profile_mismatches=item["profile_mismatches"],
            voice_jp=item["voice_jp"],
            is_homonym=force_homonym,
            kana=item["kana"],
            catch_copy=item["catch_copy"],
            name_source=item["name_source"],
            unmapped_tokens=item["unmapped_tokens"],
        )

    return records, all_profile_mismatches, schema
