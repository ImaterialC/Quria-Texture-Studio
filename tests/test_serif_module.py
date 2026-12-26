"""100% offline unit & integration tests for the Serif texture localization module."""

from __future__ import annotations

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fixtures import create_modified_fixture_db, write_fixture_dictionaries, write_solid_rgba_png
from quria.cli.main import main as cli_main
from quria.core.config import (
    OutputsConfig,
    PipelineOptions,
    QuriaConfig,
    SourceSpec,
    SourcesConfig,
    discover_jp_textures,
    save_config,
)
from quria.core.guards import ProtectedFolderGuard, ProtectedPathError, sha256_file
from quria.core.plugin import (
    BUCKET_EXISTING,
    BUCKET_MISSING_MASTER,
    BUCKET_SPECIAL_STYLE,
    BUCKET_UNMAPPED_TEXT,
)
from quria.core.recolor import PIL_AVAILABLE
from quria.modules import NameTextureModule, SerifTextureModule
from quria.modules.name.assets import CHARA_NAME_RE
from quria.modules.serif.assets import CHARA_SERIF_RE, format_variant_key, variant_display_label
from quria.modules.serif.layout import render_serif_png, resolve_serif_font
from quria.modules.serif.text_resolver import SerifTextResolver, add_serif_override

if PIL_AVAILABLE:
    from PIL import Image


def _build_serif_workspace(root: Path) -> QuriaConfig:
    """Create a complete offline Serif workspace with nested CDN layout, Crunchyroll/, Manual/, and Text/Character/."""
    db_path = root / "master.db"
    create_modified_fixture_db(db_path)
    names_dict, va_dict, unit_names, name_overrides = write_fixture_dictionaries(root)

    # Create Text/Character/*.txt sibling alongside 1_Names.txt
    char_txt_dir = names_dict.parent
    (char_txt_dir / "Pecorine.txt").write_text(
        "\n".join(
            [
                "##Profile##",
                "いつも元気な腹ペコ少女=Always energetic hungry girl",
                "お腹ぺこぺこですよ！\\nさあ食べましょう！=I'm super hungry!\nLet's eat right now!",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    # Nested CDN tree matching real D:/CDN/a/unit/{serif,name} layout
    cdn_root = root / "CDN"
    jp_serif_dir = cdn_root / "a/unit/serif"
    jp_name_dir = cdn_root / "a/unit/name"
    pink = (255, 118, 134, 255)

    # Pecorine 105801 (base existing in Crunchyroll/, _03 mapped via override, _04 mapped via JP->Character.txt, _05 unmapped)
    write_solid_rgba_png(jp_serif_dir / "chara_serif_105801.png", 512, 64, pink)
    write_solid_rgba_png(jp_serif_dir / "chara_serif_105801_03.png", 1024, 32, pink)
    write_solid_rgba_png(jp_serif_dir / "chara_serif_105801_04.png", 512, 64, pink)
    write_solid_rgba_png(jp_serif_dir / "chara_serif_105801_05.png", 512, 64, pink)
    # Pecorine Summer 107501 (must NOT inherit 105801 — zero cross-alt cloning!)
    write_solid_rgba_png(jp_serif_dir / "chara_serif_107501.png", 512, 64, pink)
    # Eris 140901 existing in Manual/ + root manual _03
    write_solid_rgba_png(jp_serif_dir / "chara_serif_140901.png", 512, 64, pink)
    write_solid_rgba_png(jp_serif_dir / "chara_serif_140901_03.png", 1024, 64, pink)
    # Akari 100601_01 mapped with raw Japanese text (must be blocked by UNMAPPED_TEXT guardrail!)
    write_solid_rgba_png(jp_serif_dir / "chara_serif_100601_01.png", 256, 64, pink)
    # Unknown unit_id 999901 -> SPECIAL_STYLE_REVIEW
    write_solid_rgba_png(jp_serif_dir / "chara_serif_999901.png", 512, 64, pink)

    # Also place one Name PNG under a/unit/name to test recursive Name discovery too
    write_solid_rgba_png(jp_name_dir / "chara_name_1058.png", 256, 128, pink)

    en_serif_root = root / "en_textures/Alpha/Serif"
    write_solid_rgba_png(en_serif_root / "Crunchyroll/chara_serif_105801.png", 512, 32, pink)
    write_solid_rgba_png(en_serif_root / "Manual/chara_serif_140901.png", 512, 64, pink)
    write_solid_rgba_png(en_serif_root / "chara_serif_140901_03.png", 1024, 64, pink)

    from PIL import Image
    for png in en_serif_root.rglob("*.png"):
        with Image.open(png) as raw:
            image = Image.new("RGBA", raw.size)
            image.paste(pink, (10, 5, raw.width - 10, raw.height - 5))
        image.save(png)

    serif_overrides = root / "serif_overrides.json"
    serif_overrides.write_text(
        json.dumps(
            {
                "entries": {
                    "105801_03": {
                        "jp": "ヤバイですね☆ もっと強くなれました！",
                        "en": "Crazy stuff! I got even stronger!",
                    },
                    # JP transcription uses raw newline while Pecorine.txt uses literal \n -> must normalize & match!
                    "105801_04": {
                        "jp": "  お腹ぺこぺこですよ！\nさあ食べましょう！  ",
                        "en": "",
                    },
                    # Raw Japanese EN value -> must be blocked by guardrail!
                    "100601_01": {
                        "en": "アカリにおまかせっ！",
                    },
                },
                "jp_to_en": {},
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    return QuriaConfig(
        active_module="serif",
        sources=SourcesConfig(
            master_db=SourceSpec(local_path=str(db_path), prefer="local_only"),
            jp_textures=SourceSpec(local_path=str(cdn_root), prefer="local_only"),
            name_dictionary=SourceSpec(local_path=str(names_dict), prefer="local_only"),
            va_dictionary=SourceSpec(local_path=str(va_dict), prefer="local_only"),
            unit_names_fallback=SourceSpec(local_path=str(unit_names), prefer="local_only"),
            name_overrides=str(name_overrides),
            serif_overrides=str(serif_overrides),
        ),
        outputs=OutputsConfig(
            active_en_dir=str(root / "en_textures/Alpha/Name"),
            global_subdir="Global",
            recolor_subdir="Re_Color",
            reimage_subdir="Re_Image",
            manual_subdir="Manual",
            work_dir=str(root / "_work/quria_name"),
        ),
        options=PipelineOptions(embed_gallery_images=True),
    )


class TestSerifModule(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_filename_parsing_and_recursive_discovery(self) -> None:
        self.assertEqual(SerifTextureModule.parse_serif_filename("chara_serif_100101.png"), (100101, None))
        self.assertEqual(SerifTextureModule.parse_serif_filename("chara_serif_100101_05.png"), (100101, 5))
        self.assertIsNone(SerifTextureModule.parse_serif_filename("chara_name_1001.png"))
        self.assertEqual(format_variant_key(None), "base")
        self.assertEqual(format_variant_key(3), "03")
        self.assertEqual(variant_display_label("base"), "Gacha Get")
        self.assertEqual(variant_display_label("05"), "5★→6★")

        cfg = _build_serif_workspace(self.root)
        cdn_root = Path(cfg.sources.jp_textures.local_path)
        serif_found = discover_jp_textures(cdn_root, CHARA_SERIF_RE)
        name_found = discover_jp_textures(cdn_root, CHARA_NAME_RE)
        self.assertEqual(len(serif_found), 9)
        self.assertEqual(len(name_found), 1)

        # Empty directory produces 0-match warning in preflight (both Name and Serif)
        empty_dir = self.root / "empty_cdn"
        empty_dir.mkdir()
        cfg.sources.jp_textures.local_path = str(empty_dir)
        serif_preflight = {i.key: i for i in SerifTextureModule().preflight(cfg).items}
        self.assertEqual(serif_preflight["jp_texture_matches"].status, "WARNING")
        name_preflight = {i.key: i for i in NameTextureModule().preflight(cfg).items}
        self.assertEqual(name_preflight["jp_textures"].status, "MISSING")

    @unittest.skipUnless(PIL_AVAILABLE, "Pillow is required for Serif rendering tests")
    def test_serif_layout_zero_clipping_and_gradient_palette(self) -> None:
        font = resolve_serif_font()
        self.assertIsNotNone(font)
        assert font is not None

        cases = [
            ("All right! Now it's Hiyori time!", 512, 32),
            ("I've gotta live up to Mr. Knight's expectations!", 1024, 32),
            ("I think helping so many people has made me stronger!", 512, 64),
            ("So many jewels, my heart is overflowing! Let's celebrate together!", 1024, 64),
            ("Let's go!", 256, 64),
            ("First line!\nSecond line right below!", 512, 64),
        ]
        for idx, (text, w, h) in enumerate(cases):
            out = self.root / f"render_{idx}.png"
            meta = render_serif_png(text=text, width=w, height=h, font_path=font, dst_path=out)
            self.assertTrue(out.is_file())
            with Image.open(out) as im:
                self.assertEqual(im.size, (w, h))
                rgba = im.convert("RGBA")
                alpha = rgba.getchannel("A")
                _, max_a = alpha.getextrema()
                self.assertGreater(max_a, 200)
                bbox = alpha.getbbox()
                self.assertIsNotNone(bbox)
                assert bbox is not None
                # Zero canvas-boundary clipping
                self.assertGreaterEqual(bbox[0], 0, f"Left clipped on {text!r} ({w}x{h}): {bbox}")
                self.assertGreaterEqual(bbox[1], 0, f"Top clipped on {text!r} ({w}x{h}): {bbox}")
                self.assertLessEqual(bbox[2], w, f"Right clipped on {text!r} ({w}x{h}): {bbox}")
                self.assertLessEqual(bbox[3], h, f"Bottom clipped on {text!r} ({w}x{h}): {bbox}")
                # Verify coral-pink pixels on opaque pixels (with slight Lanczos overshoot tolerance)
                raw = rgba.tobytes()
                opaque = [
                    (raw[i], raw[i + 1], raw[i + 2])
                    for i in range(0, len(raw), 4)
                    if raw[i + 3] > 220
                ]
                self.assertTrue(opaque)
                # Verify exact coral-pink gradient pixels with zero RGB ringing
                self.assertTrue(all(r == 255 and 100 <= g <= 139 and 115 <= b <= 155 for r, g, b in opaque))
            if h <= 32:
                self.assertEqual(len(meta["lines"]), 1)

    @unittest.skipUnless(PIL_AVAILABLE, "Pillow is required for full Serif pipeline test")
    def test_full_serif_run_guardrail_roundtrip_validate_and_promote(self) -> None:
        cfg = _build_serif_workspace(self.root)
        en_root = cfg.active_en_path_for("serif")
        crunchy_png = en_root / "Crunchyroll/chara_serif_105801.png"
        manual_png = en_root / "Manual/chara_serif_140901.png"
        crunchy_sha_before = sha256_file(crunchy_png)
        manual_sha_before = sha256_file(manual_png)

        # ProtectedFolderGuard must block writes/deletes into legacy Crunchyroll/
        guard = ProtectedFolderGuard(en_root)
        with self.assertRaises(ProtectedPathError):
            guard.assert_run_writable(crunchy_png)
        with self.assertRaises(ProtectedPathError):
            guard.assert_promote_writable(crunchy_png, allow_global_add_only=True)
        with self.assertRaises(ProtectedPathError):
            guard.assert_deletable(crunchy_png)

        mod = SerifTextureModule()
        self.assertTrue(mod.is_implemented)
        res = mod.run(cfg, render_drafts=True, embed_images=True, allow_network=False)

        # Verify isolated serif work_dir
        serif_work = cfg.work_path_for("serif")
        self.assertNotEqual(serif_work, cfg.work_path_for("name"))
        self.assertTrue((serif_work / "reports/manifest.csv").is_file())
        self.assertTrue((serif_work / "reports/unmapped_serifs.csv").is_file())
        self.assertTrue((serif_work / "reports/gallery.html").is_file())

        by_file = {d.filename: d for d in res.decisions}
        # Stage legacy sources, preserve installed assets.
        self.assertEqual(by_file["chara_serif_105801.png"].bucket, BUCKET_SPECIAL_STYLE)
        self.assertEqual(by_file["chara_serif_105801.png"].dimension_action, "WIDTH_SQUEEZE")
        self.assertAlmostEqual(by_file["chara_serif_105801.png"].resize_scale, 64 / 22)
        self.assertAlmostEqual(by_file["chara_serif_105801.png"].scale_x, 512 / (492 * 64 / 22))
        self.assertIn("Squeezed_Review", by_file["chara_serif_105801.png"].output_path.parts)
        # Manual/ matching JP dimensions is preserved as EXISTING; loose root PNG is blocked from Global/ and Re_Fit/.
        self.assertEqual(by_file["chara_serif_140901.png"].bucket, BUCKET_EXISTING)
        self.assertEqual(by_file["chara_serif_140901.png"].active_en_path, manual_png)
        self.assertEqual(by_file["chara_serif_140901_03.png"].bucket, BUCKET_SPECIAL_STYLE)
        self.assertEqual(by_file["chara_serif_140901_03.png"].problem, "UNORGANIZED_ROOT_MANUAL")
        self.assertIsNone(by_file["chara_serif_140901_03.png"].output_path)
        # Mapped via serif_overrides.json
        self.assertEqual(by_file["chara_serif_105801_03.png"].bucket, BUCKET_MISSING_MASTER)
        self.assertTrue(by_file["chara_serif_105801_03.png"].draft_rendered)
        # Mapped via JP transcription normalized against Text/Character/Pecorine.txt
        self.assertEqual(by_file["chara_serif_105801_04.png"].bucket, BUCKET_MISSING_MASTER)
        self.assertEqual(by_file["chara_serif_105801_04.png"].text_source, "character_txt")
        self.assertTrue(by_file["chara_serif_105801_04.png"].draft_rendered)
        # Unmapped (never fakes from catch_copy, never cross-alt clones from 105801 -> 107501, blocks raw JP on 100601_01)
        for fname in ("chara_serif_105801_05.png", "chara_serif_107501.png", "chara_serif_100601_01.png"):
            self.assertEqual(by_file[fname].bucket, BUCKET_UNMAPPED_TEXT)
            self.assertFalse(by_file[fname].draft_rendered)
            self.assertIsNone(by_file[fname].output_path)
        # Unknown DB unit_id -> SPECIAL_STYLE_REVIEW
        self.assertEqual(by_file["chara_serif_999901.png"].bucket, BUCKET_SPECIAL_STYLE)

        # Protected folders 100% untouched after run
        self.assertEqual(sha256_file(crunchy_png), crunchy_sha_before)
        self.assertEqual(sha256_file(manual_png), manual_sha_before)

        # Portable Base64 gallery HTML contains module_label="Serif", variant labels, and Base64 PNGs
        gallery_text = (serif_work / "reports/gallery.html").read_text(encoding="utf-8")
        self.assertIn("Module: <code>Serif</code>", gallery_text)
        self.assertIn("data:image/png;base64,", gallery_text)
        self.assertIn("Crazy stuff! I got even stronger!", gallery_text)
        self.assertIn("3★→4★", gallery_text)

        # Preview builder + contact sheets + QA validator
        prev = mod.build_previews(cfg, embed_images=True, allow_network=False)
        self.assertTrue(prev["gallery"].is_file())
        self.assertTrue(prev["sheets"]["draft"])
        summary = mod.validate(cfg, check_git_clean=False, allow_network=False)
        self.assertEqual(summary.draft_rendered_count, 2)
        self.assertEqual(summary.unmapped_jp_count, 3)

        # Production validation must reject aliases that AlphaSwap maps to the same key.
        hash_alias = en_root / "Re_Image/Pecorine/chara_serif_105801 [deadbeef].png"
        write_solid_rgba_png(hash_alias, 512, 64, (255, 118, 134, 255))
        with self.assertRaisesRegex(RuntimeError, "AlphaSwap exact ordinal scope") as collision:
            mod.validate(cfg, check_git_clean=False, allow_network=False)
        self.assertIn("chara_serif_105801", str(collision.exception))
        hash_alias.unlink()

        # Incremental mode preserves short-circuiting installed assets into EXISTING
        cfg.options.reference_mode = "incremental"
        inc_by_file = {d.filename: d for d in mod.run(cfg, render_drafts=True, embed_images=True, allow_network=False).decisions}
        self.assertEqual(inc_by_file["chara_serif_140901.png"].bucket, BUCKET_EXISTING)
        cfg.options.reference_mode = "auto"

        # Round-trip test: fill unmapped_serifs.csv for 107501 and feed straight back as serif_dictionary!
        unmapped_csv = serif_work / "reports/unmapped_serifs.csv"
        with unmapped_csv.open("r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
            fieldnames = list(rows[0].keys())
        self.assertIn("jp_text", fieldnames)
        self.assertIn("en_text", fieldnames)
        for row in rows:
            if row["filename"] == "chara_serif_107501.png":
                row["en_text"] = "Summer beach time! Let's go!"
        filled_csv = self.root / "filled_serifs.csv"
        with filled_csv.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writeheader()
            w.writerows(rows)

        cfg.sources.serif_dictionary = SourceSpec(local_path=str(filled_csv), prefer="local_only")
        res2 = mod.run(cfg, render_drafts=True, embed_images=True, allow_network=False)
        by_file2 = {d.filename: d for d in res2.decisions}
        self.assertEqual(by_file2["chara_serif_107501.png"].bucket, BUCKET_MISSING_MASTER)
        self.assertEqual(by_file2["chara_serif_107501.png"].text_source, "serif_dictionary")
        self.assertTrue(by_file2["chara_serif_107501.png"].draft_rendered)

        # Promote transformed official artwork -> Re_Fit/ and synthetic drafts -> Re_Image/ with ZERO fan-out; Crunchyroll/ & Manual/ untouched
        promo = mod.promote(cfg, apply_changes=True, fan_out=True, allow_network=False)
        self.assertEqual(len(promo.promoted_refit), 1)
        self.assertEqual(len(promo.promoted_reimage), 3)
        self.assertTrue(any(src.name == "chara_serif_105801.png" for src, _ in promo.promoted_refit))
        self.assertEqual(len(promo.fanned_out), 0)
        self.assertTrue((en_root / "Re_Fit/Pecorine/chara_serif_105801.png").is_file())
        self.assertTrue((en_root / "Re_Image/Pecorine/chara_serif_105801_03.png").is_file())
        self.assertTrue((en_root / "Re_Image/Pecorine/chara_serif_105801_04.png").is_file())
        self.assertTrue((en_root / "Re_Image/Pecorine/chara_serif_107501.png").is_file())
        self.assertEqual(sha256_file(crunchy_png), crunchy_sha_before)
        self.assertEqual(sha256_file(manual_png), manual_sha_before)
        # Active duplicate between legacy Crunchyroll/ and promoted Re_Fit/ must fail AlphaSwap-scope validation
        with self.assertRaisesRegex(RuntimeError, "Duplicate active texture filenames detected"):
            mod.validate(cfg, check_git_clean=False, allow_network=False)

    @unittest.skipUnless(PIL_AVAILABLE, "Pillow is required for Serif CLI test")
    def test_serif_cli_round_trip_and_override_helper(self) -> None:
        cfg = _build_serif_workspace(self.root)
        cfg_path = self.root / "config.json"
        save_config(cfg, cfg_path)

        # Persist a new override via add_serif_override helper
        ovr_path = Path(cfg.sources.serif_overrides)
        add_serif_override(ovr_path, 105801, "05", "Six-star bloom power!", jp_text="星6の力です☆")
        resolver = SerifTextResolver(overrides_path=ovr_path)
        resolved = resolver.resolve(105801, "05")
        self.assertTrue(resolved.resolved)
        self.assertEqual(resolved.en_text, "Six-star bloom power!")

        rc_run = cli_main(["run", "--config", str(cfg_path), "--module", "serif", "--render-drafts", "--offline"])
        self.assertEqual(rc_run, 0)
        rc_val = cli_main(["validate", "--config", str(cfg_path), "--module", "serif", "--no-git-check", "--offline"])
        self.assertEqual(rc_val, 0)
        rc_prev = cli_main(["preview", "--config", str(cfg_path), "--module", "serif", "--embed-images", "--offline"])
        self.assertEqual(rc_prev, 0)
        rc_promo = cli_main(["promote", "--config", str(cfg_path), "--module", "serif", "--offline"])
        self.assertEqual(rc_promo, 0)

    def test_zero_duplicate_validation_consistent_with_alphaswap_scope(self) -> None:
        from quria.core.validator import (
            verify_serif_alphaswap_scope,
            verify_unique_active_filenames,
        )

        en_root = self.root / "Alpha/Serif"
        pink = (255, 118, 134, 255)
        write_solid_rgba_png(en_root / "Global/Pecorine/chara_serif_105801.png", 512, 64, pink)
        write_solid_rgba_png(en_root / "Manual/chara_serif_140901.png", 512, 64, pink)
        write_solid_rgba_png(en_root / "Re_Fit/Pecorine/chara_serif_105801_03.png", 512, 64, pink)
        write_solid_rgba_png(en_root / "Re_Image/Pecorine/chara_serif_105801_04.png", 512, 64, pink)
        self.assertEqual(verify_unique_active_filenames(en_root, excluded_dirs=(), serif=True), 4)

        # Collisions across Manual/ vs Re_Fit/, root vs Global/, Crunchyroll/ vs Global/, [Dump]/, or hash-suffixed names must fail.
        dup_cases = [
            en_root / "Re_Fit/Eris/chara_serif_140901.png",
            en_root / "chara_serif_105801.png",
            en_root / "Crunchyroll/chara_serif_105801.png",
            en_root / "[Dump]/chara_serif_105801_04.png",
            en_root / "Re_Image/Pecorine/chara_serif_105801_03 [deadbeef].png",
        ]
        for dup_path in dup_cases:
            with self.subTest(dup=str(dup_path)):
                write_solid_rgba_png(dup_path, 512, 64, pink)
                with self.assertRaisesRegex(RuntimeError, "Duplicate active texture filenames detected"):
                    verify_serif_alphaswap_scope(en_root)
                dup_path.unlink()

    def test_serif_alphaswap_keys_match_ordinal_recursive_loader_scope(self) -> None:
        from quria.core.validator import (
            _alphaswap_collision_key,
            verify_serif_alphaswap_scope,
            verify_unique_active_filenames,
        )

        alpha_root = self.root / "Translation/en/Other/Alpha"
        serif_root = alpha_root / "Serif"
        plugin_root = self.root / "Game/BepInEx/plugins/AlphaSwap"
        extra_root = self.root / "ConfiguredExtra"
        pink = (255, 118, 134, 255)
        write_solid_rgba_png(serif_root / "Global/Pecorine/chara_serif_105801.png", 512, 64, pink)
        self.assertEqual(verify_serif_alphaswap_scope(serif_root), 1)

        # AlphaSwap compares ordinal keys, while its suffix regex and Trim collapse this hash suffix.
        upper_prefix = alpha_root / "Manual/CHARA_SERIF_105801.png"
        write_solid_rgba_png(upper_prefix, 512, 64, pink)
        self.assertNotEqual(
            _alphaswap_collision_key(Path("chara_serif_ABC.png")),
            _alphaswap_collision_key(Path("chara_serif_abc.png")),
        )
        self.assertEqual(verify_serif_alphaswap_scope(serif_root), 1)
        upper_prefix.unlink()

        duplicates = [
            (alpha_root / "[Dump]/chara_serif_105801 [deadbeef].png", ()),
            (alpha_root / "Template/chara_serif_105801_0123456789-abcdef0123.png", ()),
            (plugin_root / "chara_serif_105801.png", (plugin_root,)),
            (extra_root / "chara_serif_105801.png", ()),
        ]
        for duplicate, plugin_roots in duplicates:
            with self.subTest(path=str(duplicate)):
                write_solid_rgba_png(duplicate, 512, 64, pink)
                extra_roots = (extra_root,) if duplicate.parent == extra_root else ()
                with self.assertRaisesRegex(RuntimeError, "Duplicate active texture filenames detected"):
                    verify_serif_alphaswap_scope(
                        serif_root,
                        plugin_roots=plugin_roots,
                        extra_roots=extra_roots,
                    )
                duplicate.unlink()

        # The existing case-insensitive scan remains the separate portability guard.
        strict_case_variant = serif_root / "Manual/CHARA_SERIF_105801.png"
        write_solid_rgba_png(strict_case_variant, 512, 64, pink)
        with self.assertRaisesRegex(RuntimeError, "case-insensitive portability check"):
            verify_unique_active_filenames(serif_root, excluded_dirs=(), serif=True)
        strict_case_variant.unlink()

    def test_independent_name_and_serif_reference_resolution(self) -> None:
        from quria.core.config import config_from_dict

        cfg = _build_serif_workspace(self.root)
        # Relocate official Serif references outside active Alpha tree (reference/crunchyroll/serif/)
        archive_root = self.root / "reference/crunchyroll"
        archive_serif = archive_root / "serif"
        archive_serif.mkdir(parents=True)
        (self.root / "en_textures/Alpha/Serif/Crunchyroll/chara_serif_105801.png").replace(
            archive_serif / "chara_serif_105801.png"
        )
        (self.root / "en_textures/Alpha/Serif/Crunchyroll").rmdir()

        # Pointing global_datamine_root at a Serif-only archive must enable Serif reference audit without
        # triggering Name reference_audit or misclassifying Serif PNGs as Name datamine.
        cfg.sources.global_datamine_root = str(archive_root)
        self.assertEqual(cfg.global_serif_reference_path, archive_serif)
        self.assertIsNone(cfg.global_name_reference_path)
        self.assertTrue(cfg.reference_audit_for("serif"))
        self.assertFalse(cfg.reference_audit_for("name"))

        # Explicit serif_reference_root resolves independently from Name's global_datamine_root.
        name_ext = self.root / "external_name_only/name"
        name_ext.mkdir(parents=True)
        cfg.sources.global_datamine_root = str(name_ext.parent)
        cfg.sources.serif_reference_root = str(archive_root)
        self.assertEqual(cfg.global_name_reference_path, name_ext)
        self.assertEqual(cfg.global_serif_reference_path, archive_serif)
        self.assertTrue(cfg.reference_audit_for("name"))
        self.assertTrue(cfg.reference_audit_for("serif"))

        # Backward-compatible config loading without refit_subdir / serif_reference_root defaults cleanly.
        legacy_cfg = config_from_dict({"outputs": {"active_en_dir": str(self.root)}})
        self.assertEqual(legacy_cfg.outputs.refit_subdir, "Re_Fit")
        self.assertEqual(legacy_cfg.sources.serif_reference_root, "")


if __name__ == "__main__":
    unittest.main()
