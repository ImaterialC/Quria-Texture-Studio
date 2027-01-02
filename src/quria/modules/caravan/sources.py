"""Local, read-only sources for Caravan. No Global counterpart is needed."""

from __future__ import annotations

from configparser import ConfigParser, Error
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
import re

from quria.core.config import PreflightItem, PreflightReport, QuriaConfig
from quria.core.database import open_sqlite_readonly
from quria.core.module_paths import translation_repo_root
from quria.core.name_resolver import NameResolver, contains_japanese_script

from .render import caravan_font

PREFIX = "caravan_buddy_name_"
JP = re.compile(PREFIX + r"([0-9]{6})\.png")
MANUAL = re.compile(PREFIX + r"([0-9]{6})(?:\s*\[[^\[\]]+\])?\.png", re.I)


def manual_files(folder: Path) -> dict[str, Path]:
    # iterdir propagates missing/inaccessible directory errors, including on Promote.
    found = {}
    for path in sorted(folder.iterdir()):
        match = MANUAL.fullmatch(path.name)
        if match and path.is_file():
            found[match[1]] = path
    return found


def _alphaswap(path: Path, filenames: list[str]) -> PreflightItem:
    parser = ConfigParser(interpolation=None, strict=False)
    try:
        parser.read_string(path.read_text(encoding="utf-8-sig"))
        raw = parser.get("General", "NamePrefixes")
        prefixes = tuple(p.strip() for p in raw.split(",") if p.strip())
        blocked = [name for name in filenames if prefixes and not name.startswith(prefixes)]
        detail = (f"NamePrefixes filters {len(blocked)} Caravan files, including {blocked[0]}"
                  if blocked else "NamePrefixes accepts Caravan filenames")
        status = "WARNING" if blocked else "OK"
    except (OSError, Error, UnicodeError):
        status, detail = "WARNING", f"Cannot confirm NamePrefixes in {path}"
    return PreflightItem("alphaswap", "AlphaSwap", status, detail, str(path), required=False)


@dataclass(frozen=True)
class Inputs:
    jp: Path
    en: Path
    work: Path
    db: Path
    names: Path
    fallback: Path
    overrides: Path | None
    font: Path

    @property
    def manual(self) -> Path:
        return self.en / "Texture" / "Caravan"

    @property
    def output(self) -> Path:
        return self.en / "Other" / "Alpha" / "Caravan"

    @property
    def reports(self) -> Path:
        return self.work / "reports"

    @property
    def drafts(self) -> Path:
        return self.reports / "Draft_Rendered"

    def inventory(self) -> list[Path]:
        return sorted(p for p in self.jp.iterdir() if JP.fullmatch(p.name) and p.is_file())

    def translations(self) -> dict[int, tuple[str, str, str]]:
        resolver = NameResolver(self.overrides, self.names, self.fallback)
        with closing(open_sqlite_readonly(self.db)) as conn:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(unit_data)")}
            if not {"unit_id", "unit_name"} <= columns:
                raise ValueError("Expected unit_data.unit_id and unit_data.unit_name")
            name = "unit_name"
            if "unit_name_jp" in columns:
                name = "COALESCE(NULLIF(TRIM(unit_name_jp), ''), unit_name)"
            result = {}
            for uid, raw in conn.execute(f"SELECT unit_id, {name} FROM unit_data"):
                if not str(uid).isdigit() or not isinstance(raw, str):
                    continue
                key = int(uid)
                if key in result:
                    result[key] = ("", "", "duplicate unit_id")
                    continue
                resolved = resolver.resolve_jp_unit_name(raw)
                en = resolved.en_name.strip() if resolved.resolved else ""
                result[key] = (raw, "" if contains_japanese_script(en) else en, resolved.source)
        return result


def resolve(config: QuriaConfig) -> Inputs:
    jp = config.jp_source_for("caravan").resolved_local_path(config.base_dir)
    root = config.resolve_path(config.outputs.active_en_dir)
    if not root or not jp:
        raise ValueError("Select a local JP datamine and a PriconneRe-TL root")
    repo = translation_repo_root(root)
    en = repo / "src" / "BepInEx" / "Translation" / "en"
    sources = config.sources
    db = config.resolve_path(sources.caravan_db_path)
    if not db:
        db = sources.master_db.resolved_local_path(config.base_dir)
        if db and db.with_name("master_cdb_derived.db").is_file():
            db = db.with_name("master_cdb_derived.db")
    if not db:
        raise ValueError("Select a Caravan JP database")
    font = caravan_font(config.resolve_path(sources.caravan_font_path))
    if not font:
        raise ValueError("Select a bold Caravan font")
    paths = Inputs(
        jp, en, config.work_path_for("caravan"), db,
        sources.name_dictionary.resolved_local_path(config.base_dir) or en / "Text/Character/1_Names.txt",
        sources.unit_names_fallback.resolved_local_path(config.base_dir) or en / "Other/unit_names.txt",
        config.name_overrides_path, font,
    )
    if paths.output.resolve() != paths.output or paths.manual.resolve() != paths.manual:
        raise ValueError("Caravan translation folders cannot be redirected")
    for protected in (repo, jp, paths.manual.resolve(), paths.output):
        if paths.work.is_relative_to(protected) or protected.is_relative_to(paths.work):
            raise ValueError(f"Choose a Caravan work folder separate from {protected}")
    if paths.reports.resolve() != paths.reports or paths.drafts.resolve() != paths.drafts:
        raise ValueError("Caravan staging directories cannot be redirected")
    return paths


def preflight(config: QuriaConfig) -> PreflightReport:
    try:
        paths = resolve(config)
        files = paths.inventory() if paths.jp.is_dir() else []
        items = []
        for key, label, path, valid, required in (
            ("jp_textures", "JP buddy names", paths.jp, bool(files), True),
            ("caravan_db_path", "Caravan JP DB", paths.db, paths.db.is_file(), True),
            ("caravan_font_path", "Caravan font", paths.font, paths.font.is_file(), True),
            ("name_dictionary", "Name dictionary", paths.names, paths.names.is_file(), False),
            ("unit_names_fallback", "Fallback", paths.fallback, paths.fallback.is_file(), False),
            ("manual_guard", "Read-only manual folder", paths.manual, paths.manual.is_dir(), True),
            ("active_en_dir", "Promote only", paths.output,
             not paths.output.exists() or paths.output.is_dir(), True),
            ("work_dir", "Caravan work", paths.work, not paths.work.exists() or paths.work.is_dir(), True),
        ):
            status = "OK" if valid else ("MISSING" if required else "WARNING")
            items.append(PreflightItem(key, label, status, str(path), str(path), required))
        cfg = paths.en.parents[1] / "config/local.alphaswap.cfg"
        items.append(_alphaswap(cfg, [p.name for p in files] or [PREFIX + "101001.png"]))
        return PreflightReport(tuple(items))
    except (ValueError, OSError, RuntimeError) as exc:
        return PreflightReport((PreflightItem("inputs", "Caravan", "MISSING", str(exc)),))
