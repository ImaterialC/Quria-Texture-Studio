"""Offline synthetic PNG, modified DB, raw Cygames JP-only DB, and dictionary fixtures."""

from __future__ import annotations

import json
import sqlite3
import struct
import zlib
from pathlib import Path

from quria.core.config import OutputsConfig, PipelineOptions, QuriaConfig, SourceSpec, SourcesConfig
from quria.core.recolor import PIL_AVAILABLE

if PIL_AVAILABLE:
    from PIL import Image


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def write_solid_rgba_png(path: Path, width: int, height: int, rgba: tuple[int, int, int, int]) -> None:
    """Write a valid RGBA PNG using only the Python standard library."""
    path.parent.mkdir(parents=True, exist_ok=True)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    row = b"\x00" + bytes(rgba) * width
    raw = row * height
    idat = zlib.compress(raw, level=6)
    payload = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )
    path.write_bytes(payload)


def write_multitone_nameplate_png(
    path: Path,
    width: int,
    height: int,
    highlight_rgb: tuple[int, int, int],
    midtone_rgb: tuple[int, int, int],
    stroke_rgb: tuple[int, int, int],
    shadow_rgb: tuple[int, int, int] = (72, 72, 72),
) -> None:
    """Write a synthetic multi-band RGBA nameplate (transparent bg, highlight, midtone, stroke, shadow)."""
    assert PIL_AVAILABLE
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    px = img.load()
    for y in range(28, 100):
        for x in range(40, 216):
            if y < 44:
                px[x, y] = (*highlight_rgb, 255)
            elif y < 74:
                px[x, y] = (*midtone_rgb, 255)
            elif y < 90:
                px[x, y] = (*stroke_rgb, 255)
            else:
                px[x, y] = (*shadow_rgb, 200)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="PNG")


FIXTURE_UNIT_ROWS = [
    # (unit_id, rarity, unit_name_en, unit_name_jp, original_unit_id, voice_jp)
    (105801, 1, "Pecorine", "ペコリーヌ", 105801, "M・A・O"),
    (107501, 3, "Pecorine (Summer)", "ペコリーヌ（サマー）", 105801, "M・A・O"),
    (110001, 3, "Pecorine (New Year)", "ペコリーヌ（ニューイヤー）", 105801, "M・A・O"),
    (111101, 3, "Pecorine (Princess)", "ペコリーヌ（プリンセス）", 105801, "M・A・O"),
    (109501, 3, "Chieru", "チエル", 109501, "佐倉綾音"),
    (120501, 3, "Chieru (Festival)", "チエル（聖学祭）", 109501, "佐倉綾音"),
    (100601, 2, "Akari", "アカリ", 100601, "浅倉杏美"),
    (115201, 3, "Akari (Angel)", "アカリ（エンジェル）", 100601, "浅倉杏美"),
    (124001, 3, "Akari (Christmas)", "アカリ（クリスマス）", 100601, "浅倉杏美"),
    # Generic homonym with unknown suffix & different VA -> isolates to [Colab]
    (139501, 3, "Akari (OtherWorld)", "アカリ（異世界）", 139501, "早見沙織"),
    # Maho vs Garupan collab (homonym-only (GuP) on 1393 Maho)
    (101001, 3, "Maho", "マホ", 101001, "内田真礼"),
    (139201, 2, "Miho (Garupan)", "ミホ（ガルパン）", 139201, "渕上舞"),
    (139301, 3, "Maho (Garupan)", "マホ（ガルパン）", 139301, "田中理恵"),
    (139401, 3, "Erika (Garupan)", "エリカ（ガルパン）", 139401, "生天目仁美"),
    # Rin vs Rin (IM@S CG)
    (101101, 2, "Rin", "リン", 101101, "小岩井ことり"),
    (114001, 2, "Rin (Ranger)", "リン（レンジャー）", 101101, "小岩井ことり"),
    (112501, 3, "Rin (IM@S CG)", "リン（デレマス）", 112501, "福原綾香"),
    (129901, 3, "Uzuki (IM@S CG)", "ウヅキ（デレマス）", 129901, "大橋彩香"),
    # Solo Princess Forms vs data-driven Duo/Trio
    (180101, 3, "Hiyori", "ヒヨリ", 180101, "東山奈央"),
    (180201, 3, "Yui", "ユイ", 180201, "種田梨沙"),
    (180301, 3, "Rei", "レイ", 180301, "早見沙織"),
    (180401, 3, "Pecorine (Princess)", "ペコリーヌ（プリンセス）", 180401, "M・A・O"),
    (180501, 3, "Kokkoro", "コッコロ", 180501, "伊藤美来"),
    (180601, 3, "Kyaru", "キャル", 180601, "立花理香"),
    (180701, 3, "Anne & Grea", "アン＆グレア", 180701, "日笠陽子、福原綾香"),
    (170101, 3, "Anne and Grea", "アン＆グレア", 170101, "日笠陽子、福原綾香"),
    (181201, 3, "Sheffy", "シェフィ", 181201, ""),
    # Locked fan-TL overrides
    (136901, 3, "Rurui", "ルルィ", 136901, ""),
    (134701, 3, "Ho-oh", "ホウオウ", 134701, ""),
    (180801, 3, "Misogi & Mimi & Kyoka", "ミソギ＆ミミ＆キョウカ", 180801, ""),
    (126001, 3, "Qulia", "クリア", 126001, ""),
    (135301, 3, "Qulia (Summer)", "クリア（サマー）", 126001, ""),
    (132301, 3, "Louise-Marie", "ルイズマリー", 132301, ""),
    (139901, 3, "Louise-Marie (Summer)", "ルイズマリー（サマー）", 132301, ""),
    (145001, 3, "Kyoka (Summer)", "キョウカ（サマー）", 145001, ""),
    (129701, 3, "Nephi Nela", "ネフィ＝ネラ", 129701, "大久保瑠美"),
    # JP-only missing character with 2 alts
    (140101, 3, "Lyrael", "ライラエル", 140101, "河瀬茉希"),
    (140201, 3, "Lyrael (Summer)", "ライラエル（サマー）", 140101, "河瀬茉希"),
    # Karin (1185) hard-excluded from drafts
    (118501, 3, "Karin", "カリン", 118501, "洲崎綾"),
    # Excluded folder test
    (112901, 3, "Homare", "ホマレ", 112901, "大西沙織"),
    # Manual protected asset
    (140901, 3, "Eris", "エリス", 140901, "桑島法子"),
]


def create_modified_fixture_db(db_path: Path) -> None:
    """Create a synthetic Kyouka-Reference style DB (EN unit_name + unit_name_jp)."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE unit_data (
            unit_id INTEGER PRIMARY KEY,
            rarity INTEGER,
            unit_name TEXT,
            unit_name_jp TEXT,
            original_unit_id INTEGER,
            kana TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE unit_profile (
            unit_id INTEGER PRIMARY KEY,
            unit_name TEXT,
            unit_name_jp TEXT,
            voice TEXT,
            catch_copy TEXT
        )
        """
    )
    conn.executemany(
        "INSERT INTO unit_data VALUES (?, ?, ?, ?, ?, ?)",
        [(r[0], r[1], r[2], r[3], r[4], "") for r in FIXTURE_UNIT_ROWS],
    )
    conn.executemany(
        "INSERT INTO unit_profile VALUES (?, ?, ?, ?, ?)",
        [(r[0], r[2], r[3], r[5], f"Catchphrase for {r[2]}") for r in FIXTURE_UNIT_ROWS],
    )
    conn.commit()
    conn.close()


def create_raw_cygames_jp_db(
    db_path: Path,
    *,
    include_unmapped_unit: bool = True,
    omit_optional_columns: bool = True,
) -> None:
    """Create a raw Cygames JP CDN master.db (JP-only unit_name, NO unit_name_jp).

    When `omit_optional_columns=True`, omits `original_unit_id`, `kana`, and `catch_copy`
    to verify defensive PRAGMA table_info column probing never fails with OperationalError.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    if omit_optional_columns:
        conn.execute(
            """
            CREATE TABLE unit_data (
                unit_id INTEGER PRIMARY KEY,
                rarity INTEGER,
                unit_name TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE unit_profile (
                unit_id INTEGER PRIMARY KEY,
                unit_name TEXT,
                voice TEXT
            )
            """
        )
    else:
        conn.execute(
            """
            CREATE TABLE unit_data (
                unit_id INTEGER PRIMARY KEY,
                rarity INTEGER,
                unit_name TEXT,
                original_unit_id INTEGER,
                kana TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE unit_profile (
                unit_id INTEGER PRIMARY KEY,
                unit_name TEXT,
                voice TEXT,
                catch_copy TEXT
            )
            """
        )

    rows = list(FIXTURE_UNIT_ROWS)
    if include_unmapped_unit:
        rows.append((199101, 3, "", "未知キャラ", 199101, "河瀬茉希"))

    if omit_optional_columns:
        conn.executemany(
            "INSERT INTO unit_data VALUES (?, ?, ?)",
            [(r[0], r[1], r[3]) for r in rows],
        )
        conn.executemany(
            "INSERT INTO unit_profile VALUES (?, ?, ?)",
            [(r[0], r[3], r[5]) for r in rows],
        )
    else:
        conn.executemany(
            "INSERT INTO unit_data VALUES (?, ?, ?, ?, ?)",
            [(r[0], r[1], r[3], r[4], "") for r in rows],
        )
        conn.executemany(
            "INSERT INTO unit_profile VALUES (?, ?, ?, ?)",
            [(r[0], r[3], r[5], "JP Catch Copy") for r in rows],
        )
    conn.commit()
    conn.close()


def write_fixture_dictionaries(root: Path) -> tuple[Path, Path, Path, Path]:
    """Write synthetic 1_Names.txt, 2_Voice Actress.txt, unit_names.txt, and name_overrides.json."""
    names_dict = root / "dicts/1_Names.txt"
    va_dict = root / "dicts/2_Voice Actress.txt"
    unit_names = root / "dicts/unit_names.txt"
    overrides = root / "dicts/name_overrides.json"
    names_dict.parent.mkdir(parents=True, exist_ok=True)

    names_dict.write_text(
        "\n".join(
            [
                "// Comment line should be ignored",
                "Homare's dragon",
                'sr:"^([べ-ヺー＆＝]+)(（.+）)? が仲間になりました。$"=$1$2 has become a friend.',
                "ペコリーヌ=Pecorine",
                "チエル=Chieru",
                "アカリ=Akari",
                "マホ=Maho",
                "ミホ=Miho",
                "エリカ=Erika",
                "リン=Rin",
                "ヒヨリ=Hiyori",
                "ユイ=Yui",
                "レイ=Rei",
                "コッコロ=Kokkoro",
                "キャル=Kyaru",
                "シェフィ=Sheffy",
                "ライラエル=Lyrael",
                "カリン=Karin",
                "ホマレ=Homare",
                "エリス=Eris",
                "ルルィ=Rurui",
                "キョウカ=Kyouka",
                "クリア=Quria",
                "ホウオウ=Ho-oh",
                "ルイズマリー=Louise Marie",
                "アン＆グレア=Anne&Grea",
                "ミソギ＆ミミ＆キョウカ=Misogi&Mimi&Kyouka",
                "（サマー）= (Summer)",
                "（ニューイヤー）= (New Year)",
                "（プリンセス）= (Princess)",
                "（聖学祭）= (Festival)",
                "（エンジェル）= (Angel)",
                "（クリスマス）= (Christmas)",
                "（レンジャー）= (Ranger)",
                "（ガルパン）= (Girls und Panzer)",
                "（デレマス）= (Deremas)",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    va_dict.write_text(
        "\n".join(
            [
                "伊藤美来=Miku Itō",
                "市ノ瀬加那=Kana Ichinose",
                "大橋彩香=Ayaka Ōhashi",
                "洲崎綾=Aya Suzaki",
                "大西沙織=Saori Ōnishi",
                "田中理恵=Rie Tanaka",
                "内田真礼=Maaya Uchida",
                "早見沙織=Saori Hayami",
                "東山奈央=Nao Tōyama",
                "種田梨沙=Risa Taneda",
                "立花理香=Rika Tachibana",
                "日笠陽子=Yōko Hikasa",
                "福原綾香=Ayaka Fukuhara",
                "浅倉杏美=Azumi Asakura",
                "佐倉綾音=Ayane Sakura",
                "小岩井ことり=Kotori Koiwai",
                "生天目仁美=Hitomi Nabatame",
                "渕上舞=Mai Fuchigami",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    unit_names.write_text(
        "\n".join(
            [
                "ウヅキ（デレマス）=Uzuki(IM@S CG);Uzuki;Deremas",
                "アカリ（異世界）=Akari(OtherWorld);AkariOW",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    overrides.write_text(
        json.dumps(
            {
                "jp_to_en": {
                    "ルルィ": "Lului",
                    "クリア": "Quria",
                    "ホウオウ": "Ho-oh",
                    "ルイズマリー": "Louise Marie",
                    "キョウカ": "Kyouka",
                    "ミソギ＆ミミ＆キョウカ": "Misogi & Mimi & Kyouka",
                    "ネフィ＝ネラ": "Nephi Nela",
                },
                "en_canonical": {
                    "rurui": "Lului",
                    "ho-oh": "Ho-oh",
                    "misogi & mimi & kyoka": "Misogi & Mimi & Kyouka",
                    "qulia": "Quria",
                    "louise-marie": "Louise Marie",
                    "kyoka": "Kyouka",
                },
                "jp_suffix_to_en": {
                    "ガルパン": "Garupan",
                    "デレマス": "IM@S CG",
                },
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    return names_dict, va_dict, unit_names, overrides


def populate_sample_workspace(
    root: Path,
    *,
    raw_jp_db: bool = False,
    include_unmapped_jp_png: bool = False,
) -> QuriaConfig:
    """Create a complete offline workspace (DB, JP textures, EN tree with Global/Manual, dicts, QuriaConfig)."""
    db_path = root / ("master_raw_jp.db" if raw_jp_db else "master_modified.db")
    if raw_jp_db:
        create_raw_cygames_jp_db(db_path, include_unmapped_unit=include_unmapped_jp_png)
    else:
        create_modified_fixture_db(db_path)

    names_dict, va_dict, unit_names, overrides = write_fixture_dictionaries(root)
    jp_dir = root / "jp_datamine"
    en_root = root / "en_textures/Name"
    work_dir = root / "_work/quria_name"

    pink_rgba = (240, 90, 150, 255)
    gold_rgba = (245, 195, 45, 255)

    if PIL_AVAILABLE:
        write_multitone_nameplate_png(
            en_root / "Global/Pecorine/chara_name_1058.png",
            256,
            128,
            highlight_rgb=(255, 244, 249),
            midtone_rgb=(245, 118, 174),
            stroke_rgb=(150, 32, 86),
        )
        write_multitone_nameplate_png(
            en_root / "Global/Pecorine/chara_name_1075.png",
            256,
            128,
            highlight_rgb=(255, 252, 240),
            midtone_rgb=(248, 200, 56),
            stroke_rgb=(146, 92, 16),
        )
        write_multitone_nameplate_png(
            en_root / "Global/Akari/chara_name_1006.png",
            256,
            128,
            highlight_rgb=(255, 244, 249),
            midtone_rgb=(245, 118, 174),
            stroke_rgb=(150, 32, 86),
        )
    else:
        write_solid_rgba_png(en_root / "Global/Pecorine/chara_name_1058.png", 256, 128, pink_rgba)
        write_solid_rgba_png(en_root / "Global/Pecorine/chara_name_1075.png", 256, 128, gold_rgba)
        write_solid_rgba_png(en_root / "Global/Akari/chara_name_1006.png", 256, 128, pink_rgba)

    write_solid_rgba_png(en_root / "Global/chieru/chara_name_1095.png", 256, 128, gold_rgba)
    write_solid_rgba_png(en_root / "Global/Maho/chara_name_1010.png", 256, 128, gold_rgba)
    write_solid_rgba_png(en_root / "Global/Rin/chara_name_1011.png", 256, 128, pink_rgba)
    write_solid_rgba_png(en_root / "Global/[Colab]/chara_name_1125.png", 256, 128, gold_rgba)

    # Strictly read-only Manual/ asset
    write_solid_rgba_png(en_root / "Manual/chara_name_1409.png", 256, 128, gold_rgba)

    # Release-excluded asset
    write_solid_rgba_png(en_root / "New folder/chara_name_1129.png", 256, 128, gold_rgba)

    jp_specs = [
        (1058, 256, 128, pink_rgba),
        (1075, 256, 128, gold_rgba),
        (1100, 256, 128, gold_rgba),  # exact match Pecorine Gold
        (1111, 512, 128, gold_rgba),  # padded same-style EXACT_MATCH
        (1205, 256, 128, gold_rgba),  # exact match Chieru Gold (folder normalized)
        (1152, 256, 128, gold_rgba),  # Akari needs recolor (256x128)
        (1240, 512, 128, gold_rgba),  # Akari needs recolor + pad (512x128)
        (1395, 256, 128, gold_rgba),  # Akari (OtherWorld) homonym -> [Colab] MISSING_MASTER
        (1010, 256, 128, gold_rgba),  # Maho existing
        (1392, 256, 128, pink_rgba),  # Miho (Garupan) non-homonym -> Miho
        (1393, 512, 128, gold_rgba),  # Maho (Garupan) homonym -> Maho (GuP)
        (1394, 512, 128, gold_rgba),  # Erika (Garupan) non-homonym -> Erika
        (1140, 256, 128, pink_rgba),  # Rin (Ranger) exact match Rin Pink
        (1125, 256, 128, gold_rgba),  # Rin (IM@S CG) existing in [Colab]
        (1299, 256, 128, gold_rgba),  # Uzuki (IM@S CG) missing master in [Colab]
        (1801, 512, 128, gold_rgba),  # Solo Hiyori Princess Form
        (1804, 512, 128, gold_rgba),  # Solo Pecorine Princess Form (padded EXACT_MATCH)
        (1807, 512, 128, gold_rgba),  # Genuine duo Anne & Grea
        (1401, 256, 128, gold_rgba),  # Lyrael missing master #1
        (1402, 256, 128, gold_rgba),  # Lyrael missing master #2
        (1185, 256, 128, gold_rgba),  # Karin missing master (hard-excluded from draft)
        (1129, 256, 128, gold_rgba),  # Homare in New folder (excluded by default)
        (1409, 256, 128, gold_rgba),  # Eris existing in Manual/
        (9999, 256, 128, gold_rgba),  # Unknown ID not in master.db
    ]
    if include_unmapped_jp_png:
        jp_specs.append((1991, 256, 128, gold_rgba))

    for tid, w, h, color in jp_specs:
        write_solid_rgba_png(jp_dir / f"chara_name_{tid}.png", w, h, color)

    return QuriaConfig(
        active_module="name",
        sources=SourcesConfig(
            master_db=SourceSpec(local_path=str(db_path), prefer="local_only"),
            jp_textures=SourceSpec(local_path=str(jp_dir), prefer="local_only"),
            name_dictionary=SourceSpec(local_path=str(names_dict), prefer="local_only"),
            va_dictionary=SourceSpec(local_path=str(va_dict), prefer="local_only"),
            unit_names_fallback=SourceSpec(local_path=str(unit_names), prefer="local_only"),
            name_overrides=str(overrides),
        ),
        outputs=OutputsConfig(
            active_en_dir=str(en_root),
            global_subdir="Global",
            recolor_subdir="Re_Color",
            reimage_subdir="Re_Image",
            manual_subdir="Manual",
            work_dir=str(work_dir),
        ),
        options=PipelineOptions(
            pad_canvas=True,
            strict_palette=False,
            include_excluded_dirs=False,
            embed_gallery_images=True,
            excluded_draft_ids=[1185],
        ),
    )
