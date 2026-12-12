"""Offline tests for schema-adaptive DB loader, 4-stage JP->EN resolver, and VA rules."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fixtures import create_modified_fixture_db, create_raw_cygames_jp_db, write_fixture_dictionaries
from quria.core.database import (
    SCHEMA_MODIFIED_EN_JP,
    SCHEMA_RAW_CYGAMES_JP,
    load_master_db,
)
from quria.core.name_resolver import (
    FALLBACK_VA_MAP,
    NameResolver,
    add_jp_override,
    load_va_translation_map,
    translate_va_name,
)
from quria.modules.name.identity import format_draft_display_name, make_identity_resolver


class TestDatabaseAndResolver(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.names_dict, self.va_dict, self.unit_names, self.overrides = write_fixture_dictionaries(self.root)
        self.resolver = NameResolver(
            overrides_path=self.overrides,
            names_dict_path=self.names_dict,
            unit_names_path=self.unit_names,
        )
        self.identity_fn = make_identity_resolver(self.resolver)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_modified_and_raw_cygames_jp_db_resolve_identically(self) -> None:
        mod_db = self.root / "modified.db"
        raw_db = self.root / "raw_jp.db"
        create_modified_fixture_db(mod_db)
        create_raw_cygames_jp_db(raw_db, include_unmapped_unit=True, omit_optional_columns=True)

        mod_recs, _, mod_schema = load_master_db(mod_db, self.resolver, set(), {"maho": "Maho"}, self.identity_fn)
        raw_recs, _, raw_schema = load_master_db(raw_db, self.resolver, set(), {"maho": "Maho"}, self.identity_fn)

        self.assertEqual(mod_schema.schema_kind, SCHEMA_MODIFIED_EN_JP)
        self.assertEqual(raw_schema.schema_kind, SCHEMA_RAW_CYGAMES_JP)
        self.assertFalse(raw_schema.has_unit_name_jp)
        self.assertFalse(raw_schema.has_original_unit_id)
        self.assertFalse(raw_schema.has_kana)

        # Read-only guarantee: zero -wal / -shm sidecar files created
        for db in (mod_db, raw_db):
            self.assertFalse(Path(f"{db}-wal").exists())
            self.assertFalse(Path(f"{db}-shm").exists())

        # Locked fan-TL overrides & identities match identically across both schemas
        expected_base = {
            1369: "Lului",
            1347: "Ho-oh",
            1260: "Quria",
            1353: "Quria",
            1323: "Louise Marie",
            1399: "Louise Marie",
            1450: "Kyouka",
            1297: "Nephi Nela",
            1808: "Misogi & Mimi & Kyouka",
        }
        for tid, expected in expected_base.items():
            self.assertEqual(mod_recs[tid].base_character, expected, f"modified DB mismatch on {tid}")
            self.assertEqual(raw_recs[tid].base_character, expected, f"raw JP DB mismatch on {tid}")

        # Homonym-only (GuP) on 1393 Maho vs stripped 1392 Miho & 1394 Erika in BOTH schemas
        for label, recs in (("modified", mod_recs), ("raw_jp", raw_recs)):
            self.assertFalse(recs[1010].is_collab, label)
            self.assertTrue(recs[1393].is_collab, label)
            self.assertTrue(recs[1393].is_homonym, label)
            self.assertEqual(format_draft_display_name(recs[1393]), "Maho (GuP)", label)
            self.assertFalse(recs[1392].is_homonym, label)
            self.assertFalse(recs[1394].is_homonym, label)
            self.assertEqual(format_draft_display_name(recs[1392]), "Miho", label)
            self.assertEqual(format_draft_display_name(recs[1394]), "Erika", label)
            # Solo Princess Forms are NOT duos; explicit & / ＆ ARE duos
            for solo_id in (1801, 1802, 1803, 1804, 1805, 1806, 1812):
                self.assertFalse(recs[solo_id].is_duo, f"{label} {solo_id}")
            self.assertTrue(recs[1807].is_duo, label)
            self.assertTrue(recs[1701].is_duo, label)
            self.assertEqual(recs[1807].folder_name, "[Duo]", label)

        # Unmapped JP guardrail: 1991 未知キャラ is flagged, NEVER silently passed through
        unmapped = raw_recs[1991]
        self.assertEqual(unmapped.mapping_status, "UNMAPPED_JP_NAME")
        self.assertEqual(unmapped.unit_name, "")
        self.assertEqual(unmapped.unit_name_jp, "未知キャラ")
        self.assertIn("未知キャラ", unmapped.unmapped_tokens)

    def test_add_jp_override_resolves_previously_unmapped_name(self) -> None:
        res_before = self.resolver.resolve_jp_unit_name("未知キャラ（サマー）")
        self.assertFalse(res_before.resolved)
        self.assertEqual(res_before.source, "unmapped")

        add_jp_override(self.overrides, "未知キャラ", "Michi")
        reloaded = NameResolver(
            overrides_path=self.overrides,
            names_dict_path=self.names_dict,
            unit_names_path=self.unit_names,
        )
        res_after = reloaded.resolve_jp_unit_name("未知キャラ（サマー）")
        self.assertTrue(res_after.resolved)
        self.assertEqual(res_after.en_name, "Michi (Summer)")
        self.assertEqual(res_after.source, "override")

    def test_va_translation_macrons_and_mao_protection(self) -> None:
        va_map = load_va_translation_map(self.va_dict)
        self.assertEqual(translate_va_name("M・A・O", va_map), "M・A・O")
        self.assertEqual(translate_va_name("Ｍ・Ａ・Ｏ", va_map), "M・A・O")
        self.assertEqual(translate_va_name("M・A・O・伊藤美来", va_map), "M・A・O & Miku Itō")
        self.assertEqual(translate_va_name("市ノ瀬加那", va_map), "Kana Ichinose")
        self.assertEqual(translate_va_name("河瀬茉希", va_map), "Maki Kawase")
        self.assertEqual(translate_va_name("ファイルーズあい", va_map), "Fairouz Ai")
        self.assertEqual(translate_va_name("伊藤美来/市ノ瀬加那", va_map), "Miku Itō & Kana Ichinose")
        self.assertEqual(
            translate_va_name("伊藤美来、大橋彩香、洲崎綾", va_map),
            "Miku Itō, Ayaka Ōhashi & Aya Suzaki",
        )
        self.assertEqual(FALLBACK_VA_MAP["大久保瑠美"], "Rumi Ōkubo")
        self.assertEqual(FALLBACK_VA_MAP["桑島法子"], "Hōko Kuwashima")
        self.assertEqual(translate_va_name("大久保瑠美", FALLBACK_VA_MAP), "Rumi Ōkubo")
        self.assertEqual(translate_va_name("桑島法子", FALLBACK_VA_MAP), "Hōko Kuwashima")


if __name__ == "__main__":
    unittest.main()
