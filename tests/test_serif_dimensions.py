"""Offline coverage for Serif source routing, triage and promotion."""
from __future__ import annotations

import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

from test_serif_module import _build_serif_workspace
from quria.core.guards import ProtectedPathError
from quria.modules.serif.dimensions import measure, review_transform, suspected_two_line
from quria.modules.serif.layout import SerifFitError, render_serif_png, resolve_serif_font
from quria.modules.serif.module import SerifTextureModule
from quria.modules.serif.text_resolver import add_serif_override


def banner(path, size, *boxes):
    im = Image.new("RGBA", size)
    for box in boxes:
        im.paste((255, 102, 120, 211), box)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def assert_nonempty_canvas_fit(image, target):
    assert image.size == target
    bounds = image.getchannel("A").getbbox()
    assert bounds is not None
    left, top, right, bottom = bounds
    assert 0 <= left < right <= target[0]
    assert 0 <= top < bottom <= target[1]
    return bounds


class TestSerifDimensions(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cfg = _build_serif_workspace(self.root)
        self.en = self.cfg.active_en_path_for("serif")
        self.work = self.cfg.work_path_for("serif")
        self.mod = SerifTextureModule()
        self.legacy = self.en / "Crunchyroll/chara_serif_105801.png"
        self.variant = "chara_serif_105801_05.png"

    def run_offline(self):
        result = self.mod.run(self.cfg, allow_network=False)
        self.reports = result.reports
        return {d.filename: d for d in result.decisions}

    def validate(self):
        return self.mod.validate(self.cfg, check_git_clean=False, allow_network=False)

    def test_mixed_sources_and_manual_priority(self):
        self.cfg.sources.global_datamine_root = str(self.root / "english")
        external = self.root / "english/a/unit/serif"
        primary = banner(external / self.variant, (512, 64), (10, 10, 100, 30))
        secondary = banner(self.en / "Global/Pecorine" / self.variant, (512, 64), (4, 7, 34, 25))
        root = self.en / "chara_serif_140901_03.png"
        ref = banner(external / root.name, (1024, 64), (40, 8, 900, 56))
        other = banner(self.en / "Global/Pecorine/chara_serif_107501.png", (512, 64), (5, 6, 495, 49))
        data = self.run_offline()
        self.assertEqual(self.cfg.global_serif_reference_path, external)
        self.assertEqual(data[self.variant].reference_origin, "EXTERNAL_GLOBAL")
        self.assertEqual(data[self.variant].active_en_path, secondary)
        self.assertEqual(data[self.variant].source_en_path, primary)
        self.assertEqual(data[other.name].reference_path, other)
        self.assertEqual(data[self.legacy.name].reference_path, self.legacy)
        self.assertEqual(data[self.legacy.name].reference_origin, "REPO_GLOBAL_FALLBACK")
        self.assertIsNone(data["chara_serif_140901.png"].reference_path)
        self.assertEqual(data[root.name].reference_path, ref)
        self.assertIsNone(data[root.name].active_en_path)
        self.assertEqual(data[root.name].source_en_path, ref)
        self.assertEqual(data[root.name].en_source_label, "External Global Datamine")
        self.assertEqual(data[root.name].output_path.read_bytes(), ref.read_bytes())

        # A loose root PNG without an external/official match is never promoted to Global/ or Re_Fit/.
        jp_loose = banner(self.root / "CDN/a/unit/serif/chara_serif_141001.png", (512, 64), (10, 10, 200, 50))
        loose_only = banner(self.en / "chara_serif_141001.png", (512, 64), (10, 10, 200, 50))
        self.assertEqual(self.run_offline()[loose_only.name].problem, "UNORGANIZED_ROOT_MANUAL")
        self.assertIsNone(self.run_offline()[loose_only.name].output_path)
        loose_only.unlink()
        jp_loose.unlink()
        with self.reports["dimension_audit"].open(encoding="utf-8-sig") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(sum(r["filename"] == self.variant for r in rows), 2)
        self.cfg.options.reference_mode = "incremental"
        self.assertEqual(self.run_offline()[self.variant].bucket, "EXISTING")
        self.cfg.sources.global_datamine_root = str(external.parent)
        self.assertEqual(self.cfg.global_serif_reference_path, external)
        self.cfg.sources.global_datamine_root = str(self.en)
        with self.assertRaises(ProtectedPathError):
            self.run_offline()

    def test_pad_trim_exact_and_stale_outputs(self):
        # Place official REFRAME reference in an external archive so active tree remains duplicate-free.
        ext_serif = self.root / "ref_archive/serif"
        src = banner(ext_serif / self.variant, (620, 64), (70, 2, 578, 62))
        self.cfg.sources.serif_reference_root = str(ext_serif.parent)
        banner(self.legacy, (256, 64), (5, 5, 250, 60))
        data = self.run_offline()
        trim = data[self.variant]
        self.assertEqual(trim.dimension_action, "REFRAME")
        self.assertTrue(trim.padded)
        self.assertEqual(data[self.legacy.name].dimension_action, "PAD")
        self.assertEqual(self.validate().staged_exact_padded, 2)
        with Image.open(trim.output_path) as image, Image.open(src) as raw:
            self.assertEqual(image.size, (512, 64))
            self.assertEqual(image.getbbox(), (2, 2, 510, 62))
            self.assertEqual(image.crop(image.getbbox()).tobytes(), raw.crop(raw.getbbox()).tobytes())
        sheets = self.mod.build_previews(self.cfg, allow_network=False)["sheets"]
        self.assertTrue(sheets["exact"] and sheets["padded"])
        dest = self.mod.approve_single(self.cfg, trim)
        self.assertTrue(dest.is_relative_to(self.en / "Global"))
        with self.assertRaises(ValueError):
            self.mod.approve_single(self.cfg, trim)
        self.cfg.options.pad_canvas = False
        self.assertIsNone(self.run_offline()[self.legacy.name].output_path)
        self.assertFalse(trim.output_path.exists())
        banner(trim.output_path, (512, 64), (5, 5, 490, 59))
        with self.assertRaisesRegex(RuntimeError, "Unreferenced"):
            self.validate()
        # Recreate clean run without Manual/ override conflict
        self.legacy.unlink()
        self.run_offline()
        self.validate()

    def test_dimension_and_pixel_validator(self):
        data = self.run_offline()
        staged = data[self.legacy.name].output_path
        saved = staged.read_bytes()
        for mutation in ("size", "center", "border"):
            with self.subTest(mutation):
                with Image.open(staged) as im:
                    image = im.convert("RGBA")
                if mutation == "size":
                    image = image.crop((0, 0, 500, 64))
                else:
                    image.putpixel((0, 2) if mutation == "border" else (150, 32), (0, 0, 0, 1))
                image.save(staged)
                with self.assertRaises(RuntimeError):
                    self.validate()
                with self.assertRaises(RuntimeError):
                    self.mod.approve_single(self.cfg, data[self.legacy.name])
                staged.write_bytes(saved)
        # Incremental mode short-circuits matching installed assets to EXISTING and validates them.
        self.cfg.options.reference_mode = "incremental"
        self.run_offline()
        banner(self.en / "Manual/chara_serif_140901.png", (512, 32), (10, 5, 460, 28))
        with self.assertRaisesRegex(RuntimeError, "EXISTING"):
            self.validate()
        self.cfg.options.reference_mode = "auto"
        self.assertNotEqual(self.run_offline()["chara_serif_140901.png"].bucket, "EXISTING")

    def test_crunchyroll_priority_over_promoted_global_and_reimage_reproduction(self):
        from quria.core.guards import sha256_file
        from quria.core.plugin import BUCKET_EXACT_MATCH, BUCKET_MISSING_MASTER

        for use_external_archive in (False, True):
            with TemporaryDirectory() as tmp:
                root = Path(tmp)
                cfg = _build_serif_workspace(root)
                en = cfg.active_en_path_for("serif")
                legacy = en / "Crunchyroll/chara_serif_105801.png"
                installed_global = banner(en / "Global/Pecorine/chara_serif_105801.png", (512, 64), (10, 5, 502, 60))
                installed_reimage = banner(en / "Re_Image/Pecorine/chara_serif_105801_03.png", (1024, 32), (10, 4, 900, 28))

                if use_external_archive:
                    legacy.unlink()
                    ext_serif = root / "reference/crunchyroll/serif"
                    crunchy = banner(ext_serif / "chara_serif_105801.png", (256, 64), (5, 5, 250, 60))
                    cfg.sources.serif_reference_root = str(ext_serif.parent)
                    expected_ref_label = "External Global Datamine"
                else:
                    crunchy = banner(legacy, (256, 64), (5, 5, 250, 60))
                    expected_ref_label = "Patch — Crunchyroll/ (Legacy Fallback)"

                with self.subTest(use_external_archive=use_external_archive):
                    cfg.options.reference_mode = "auto"
                    self.assertTrue(cfg.reference_audit_for("serif"))

                    global_sha = sha256_file(installed_global)
                    reimage_sha = sha256_file(installed_reimage)
                    crunchy_sha = sha256_file(crunchy)

                    result = self.mod.run(cfg, allow_network=False)
                    data = {d.filename: d for d in result.decisions}
                    padded = data["chara_serif_105801.png"]
                    self.assertEqual(padded.bucket, BUCKET_EXACT_MATCH)
                    self.assertEqual(padded.dimension_action, "PAD")
                    self.assertTrue(padded.padded)
                    self.assertEqual(padded.reference_path, crunchy)
                    self.assertEqual(padded.source_en_path, crunchy)
                    self.assertEqual(padded.active_en_path, installed_global)
                    self.assertEqual(padded.active_en_dimensions, "512x64")
                    self.assertEqual(padded.reference_dimensions, "256x64")
                    self.assertTrue(padded.output_path and padded.output_path.is_file())
                    self.assertIn("Staged_Exact_Match", padded.output_path.parts)

                    draft = data["chara_serif_105801_03.png"]
                    self.assertEqual(draft.bucket, BUCKET_MISSING_MASTER)
                    self.assertTrue(draft.draft_rendered)
                    self.assertEqual(draft.active_en_path, installed_reimage)
                    self.assertTrue(draft.output_path and draft.output_path.is_file())
                    self.assertIn("Draft_Rendered", draft.output_path.parts)

                    if use_external_archive:
                        self.mod.validate(cfg, check_git_clean=False, allow_network=False)
                    else:
                        with self.assertRaisesRegex(RuntimeError, "Duplicate active texture filenames detected"):
                            self.mod.validate(cfg, check_git_clean=False, allow_network=False)

                    promo = self.mod.promote(cfg, apply_changes=True, allow_network=False)
                    self.assertNotIn("chara_serif_105801.png", [d.name for _, d in promo.promoted_global])
                    self.assertNotIn("chara_serif_105801_03.png", [d.name for _, d in promo.promoted_reimage])
                    with self.assertRaises(ValueError):
                        self.mod.approve_single(cfg, padded)
                    with self.assertRaises(ValueError):
                        self.mod.approve_single(cfg, draft)

                    self.assertEqual(sha256_file(installed_global), global_sha)
                    self.assertEqual(sha256_file(installed_reimage), reimage_sha)
                    self.assertEqual(sha256_file(crunchy), crunchy_sha)

                    gallery = result.reports["gallery"].read_text(encoding="utf-8")
                    self.assertIn("Existing (3)", gallery)
                    self.assertIn(f"Global Datamine — {expected_ref_label} (256x64)", gallery)
                    self.assertIn("Existing — Patch — Global/ (Installed) (512x64)", gallery)
                    self.assertIn("Product — Staged Output — Lossless Pad (512x64)", gallery)

    def test_squeeze_and_overflow(self):
        for w, action in [(508, "REFRAME"), (509, "REFRAME"), (512, "REFRAME"),
                          (513, "SQUEEZE"), (2032, "SQUEEZE"), (2033, "SQUEEZE")]:
            with self.subTest(width=w):
                im = Image.new("RGBA", (w + 20, 64))
                im.paste("white", (10, 4, w + 10, 60))
                self.assertEqual(measure(im, (512, 64)).action, action)
        # Relocate official reference outside active tree so post-promote validate() sees zero duplicates.
        ext_serif = self.root / "ext_ref/serif"
        self.legacy.unlink()
        ext_legacy = banner(ext_serif / self.legacy.name, (1024, 32), (4, 3, 1020, 29))
        banner(self.en / self.variant, (512, 64), (10, 1, 450, 63))
        overflow = ext_serif / "chara_serif_105801_03.png"
        banner(overflow, (512, 64), (5, 4, 490, 59))
        self.cfg.sources.serif_reference_root = str(ext_serif.parent)
        data = self.run_offline()
        squeezed = data[ext_legacy.name]
        self.assertAlmostEqual(squeezed.scale_x, 512 / (1016 * 64 / 26), places=6)
        self.assertIn("Squeezed_Review", squeezed.output_path.parts)
        self.assertEqual(squeezed.resize_scale, 64 / 26)
        self.assertEqual(squeezed.height_ratio, 1.0)
        with Image.open(squeezed.output_path) as im:
            assert_nonempty_canvas_fit(im, (512, 64))
        self.assertEqual(data[self.variant].problem, "UNORGANIZED_ROOT_MANUAL")
        self.assertEqual(data[overflow.name].mapping_status, "DIMENSION_MISMATCH")
        self.assertTrue(data[overflow.name].draft_rendered)
        self.assertIn(overflow.name, self.reports["unmapped_serifs"].read_text(encoding="utf8"))
        self.assertIn(overflow.name, self.reports["special_review"].read_text(encoding="utf8"))
        self.assertIn("Squash ", self.reports["gallery"].read_text(encoding="utf8"))
        self.assertIn("Resize ", self.reports["gallery"].read_text(encoding="utf8"))
        self.validate()
        result = self.mod.promote(self.cfg, apply_changes=True, allow_network=False)
        self.assertIn(ext_legacy.name, [dest.name for _, dest in result.promoted_refit])
        self.assertNotIn(ext_legacy.name, [dest.name for _, dest in result.promoted_reimage])
        self.assertNotIn(ext_legacy.name, [dest.name for _, dest in result.promoted_global])
        self.assertTrue((self.en / "Re_Fit/Pecorine" / ext_legacy.name).is_file())
        self.assertIn(overflow.name, [dest.name for _, dest in result.promoted_reimage])
        self.validate()

    def test_two_line_hold_and_verified_replacement(self):
        banner(self.legacy, (512, 64), (4, 5, 502, 26), (4, 33, 502, 60))
        first = self.run_offline()[self.legacy.name]
        self.assertTrue(first.suspected_two_line)
        self.assertIn("Unwrapped_Review", first.output_path.parts)
        self.assertEqual(first.problem, "TWO_LINE_UNWRAPPED")
        self.assertIn("TWO_LINE", self.reports["gallery"].read_text(encoding="utf8"))
        stale = self.work / "Staged_Exact_Match/Pecorine" / self.legacy.name
        banner(stale, (512, 64), (4, 5, 502, 26), (4, 33, 502, 60))
        first.output_path = stale
        with self.assertRaises(ValueError):
            self.mod.approve_single(self.cfg, first)
        result = self.mod.promote(self.cfg, allow_network=False)
        self.assertNotIn(stale, [src for src, _ in result.promoted_global])
        add_serif_override(self.cfg.serif_overrides_path, 105801, "base", "Let's\nbegin!")
        second = self.run_offline()[self.legacy.name]
        self.assertTrue(second.draft_rendered and second.suspected_two_line)
        self.assertEqual(second.target_text_en, "Let's begin!")
        self.assertIn(self.legacy.name, self.reports["unmapped_serifs"].read_text(encoding="utf8"))
        self.assertTrue(self.mod.approve_single(self.cfg, second).is_relative_to(self.en / "Re_Image"))
        self.assertFalse((self.en / "Global/Pecorine" / self.legacy.name).exists())

    def test_separated_bands_and_detached_dots(self):
        alpha = Image.new("L", (256, 64))
        alpha.paste(255, (5, 32, 245, 52))
        alpha.paste(255, (30, 19, 34, 23))
        alpha.paste(255, (82, 15, 84, 26))
        self.assertFalse(suspected_two_line(alpha))
        alpha.paste(255, (6, 4, 222, 22))
        alpha.paste(2, (0, 23, 256, 32))
        self.assertTrue(suspected_two_line(alpha))

    def test_width_only_squash_floor_and_height(self):
        single = Image.new("RGBA", (2032, 64))
        single.paste((255, 102, 120, 211), (0, 4, 2032, 60))
        fit = measure(single, (512, 64))
        self.assertEqual(fit.action, "SQUEEZE")
        self.assertAlmostEqual(fit.scale, 512 / 2032)
        self.assertEqual(measure(single, (511, 64)).action, "SQUEEZE")

        line = Image.new("RGBA", (1000, 32))
        line.paste((255, 102, 120, 211), (0, 4, 1000, 28))
        out, action, scale = review_transform(line, (254, 32))
        self.assertEqual(action, "WIDTH_SQUEEZE")
        self.assertAlmostEqual(scale, 254 / (1000 * 32 / 24))
        bounds = out.getchannel("A").getbbox()
        self.assertEqual(bounds, (0, 0, 254, 32))
        self.assertEqual(review_transform(line, (253, 32))[1], "WIDTH_SQUEEZE")

        two = Image.new("RGBA", (256, 64))
        two.paste((255, 102, 120, 211), (4, 4, 52, 24))
        two.paste((255, 102, 120, 211), (10, 40, 57, 60))
        stitched, action, scale = review_transform(two, (29, 32))
        self.assertEqual(action, "TWO_LINE_UNWRAPPED")
        self.assertGreaterEqual(scale, 0.10)
        stitched_bounds = stitched.getchannel("A").getbbox()
        self.assertEqual(stitched_bounds, (0, 0, 29, 32))
        narrower, narrow_action, narrow_scale = review_transform(two, (28, 32))
        self.assertEqual(narrow_action, "TWO_LINE_UNWRAPPED")
        self.assertGreaterEqual(narrow_scale, 0.10)
        assert_nonempty_canvas_fit(narrower, (28, 32))

    def test_render_limits(self):
        font = resolve_serif_font()
        out = self.root / "render.png"
        wide = self.root / "render-wide.png"
        for height, floor in [(32, 16), (64, 20)]:
            text = "Wide\\nwords\n" + "W" * 7
            meta = render_serif_png(text, 256, height, font, out)
            calibrated_size = max(floor, round(height * 0.94))
            self.assertEqual(meta["font_size"], calibrated_size)
            self.assertTrue(0.10 <= meta["scale_x"] <= 1)
            self.assertEqual(meta["scale_warning"], meta["scale_x"] < .7 or meta["height_ratio"] < 1.0)
            self.assertEqual(meta["lines"], ["Wide words " + "W" * 7])
            full = render_serif_png(text, 4096, height, font, wide)
            self.assertEqual(full["font_size"], meta["font_size"])
            with Image.open(out) as image, Image.open(wide) as full_image:
                l, t, r, b = image.getbbox()
                self.assertGreaterEqual(l, 0)
                self.assertGreaterEqual(t, 0)
                self.assertLessEqual(r, 256)
                self.assertLessEqual(b, height)
                image_box = image.getchannel("A").getbbox()
                full_box = full_image.getchannel("A").getbbox()
                self.assertIsNotNone(image_box)
                self.assertIsNotNone(full_box)
                image_height = image_box[3] - image_box[1]
                full_height = full_box[3] - full_box[1]
                # LANCZOS may legitimately zero one outer antialias row; never
                # synthesize a replacement pixel just to force exact edge bounds.
                self.assertLessEqual(abs(image_height - full_height), 1)
            out.unlink()
            wide.unlink()
            proposal = render_serif_png("W" * 1000, 256, height, font, out)
            self.assertTrue(out.is_file())
            self.assertTrue(proposal["limit_exceeded"])
            self.assertLess(proposal["scale_x"], 0.10)
            self.assertEqual(proposal["height_ratio"], 0.5)
            out.unlink()
