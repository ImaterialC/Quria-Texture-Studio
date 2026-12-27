"""Synthetic Name benchmark checks. No dependency on the local QC archive."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from quria.cli.main import build_parser
from quria.core.config import QuriaConfig
from quria.core.guards import ProtectedPathError, sha256_file
from quria.core import typography as typ
from quria.modules.name import calibration_selection as scores

if typ.PIL_AVAILABLE:
    from PIL import Image, ImageDraw, ImageFilter
    from quria.modules.name import calibration as cal, calibration_metrics as metrics


def measured(key, losses):
    return [dict(profile=key, character=name, palette=style, dimensions="256x128", id=i,
                 loss=loss, iou=85., mae=10., width=2, name_top=1, va_top=1, error="")
            for i, (name, style, loss) in enumerate(zip(
                ("Yui", "Hiyori", "Tsumugi", "Yui", "Hiyori", "Kokkoro"),
                ["PINK"] * 3 + ["GOLDEN"] * 3, losses))]


class TestSelection(unittest.TestCase):
    def test_character_weight_and_ties(self):
        a = measured("a", [0, 0, .5, 0, 0, .5])
        b = measured("b", [.20] * 6)
        self.assertEqual(scores.select(a + b), "b")  # Pair weighting would prefer a.
        self.assertEqual(scores.select(a + measured("b", [.25] * 6)), "b")
        self.assertEqual(scores.select(b + measured("a", [.20] * 6)), "a")
        b[0]["error"] = "clipped"
        self.assertEqual(scores.select(a + b), "a")

    def test_held_out_outliers_and_errors_cannot_change_fold_selection(self):
        a = measured("a", [.1] * 6)
        b = measured("b", [.2] * 6)
        self.assertEqual(scores.selections(a + b)["folds"]["Yui"], "a")
        a[0]["loss"] = a[3]["loss"] = 1.
        a[0]["error"] = "collision"
        lock = scores.selections(a + b)
        self.assertEqual(lock["folds"]["Yui"], "a")
        self.assertEqual(lock["winner"], "b")
        self.assertFalse(scores.validate_folds(lock, a + b, b)["valid"])

    def test_width_median_and_gates(self):
        control = measured("round6a", [.3] * 6)
        for row, width in zip(control, (8, 15, 21, 8, 11, 23)):
            row.update(iou=68., mae=17., width=width)
        self.assertEqual(scores.summary(control)["width"], 13)
        candidate = measured("trial", [.1] * 6)
        cv = scores.validate_folds(scores.selections(candidate), candidate, control)
        self.assertEqual(scores.clean_failures(control, candidate, cv), [])
        candidate[0]["mae"] = 19.
        self.assertTrue(any("Clean pair" in x for x in scores.clean_failures(control, candidate, cv)))
        candidate[0]["error"] = "invalid"
        self.assertTrue(scores.clean_failures(control, candidate, cv))
        self.assertIsNone(scores.select(candidate))

    def test_regression_cannot_hide_failing_subgroup(self):
        a = measured("control", [.2] * 6)
        a[0]["dimensions"] = "512x128"
        b = [dict(r, mae=5) for r in a]
        self.assertFalse(scores.regression_failures(a, b))
        b[0]["mae"] = 11
        self.assertIn("512x128", str(scores.regression_failures(a, b)))
        self.assertTrue(scores.regression_failures(a, b[1:]))
        self.assertTrue(scores.regression_failures([], []))

    def test_cli_is_offline_and_name_only(self):
        args = build_parser().parse_args(["calibrate-name"])
        self.assertTrue(args.offline)
        self.assertEqual(args.module, "name")


@unittest.skipUnless(typ.PIL_AVAILABLE, "Pillow required")
class TestMeasurements(unittest.TestCase):
    @staticmethod
    def plate(top=4, width=100, color=(230, 85, 160, 255)):
        image = Image.new("RGBA", (256, 128))
        draw = ImageDraw.Draw(image)
        draw.rectangle((60, top, 60 + width - 1, 55), fill=color)
        draw.rectangle((24, 82, 228, 113), fill=(255, 255, 255, 130))
        draw.rectangle((40, 87, 200, 106), fill="white")
        return image

    def test_geometry_and_symmetry(self):
        a, b = self.plate(), self.plate(7, 104)
        forward = metrics.pair_metrics(a, b)
        self.assertEqual(forward, metrics.pair_metrics(b, a))
        self.assertEqual((forward["width"], forward["name_top"], forward["va_top"]), (4, 3, 0))
        self.assertGreater(forward["loss"], 0)
        self.assertEqual(metrics.pair_metrics(a, a)["loss"], 0)
        a.putpixel((0, 0), (255, 130, 58, 0))
        self.assertEqual(metrics.pair_metrics(a, self.plate())["loss"], 0)

    def test_color_and_blur(self):
        a, b = self.plate(), self.plate(color=(192, 135, 31, 255))
        self.assertEqual(metrics.pair_metrics(a, b)["iou"], 100)
        self.assertGreater(metrics.pair_metrics(a, b)["mae"], 0)
        diag = metrics.diagnostics(a)
        self.assertIsNone(diag["shadow"])
        self.assertNotEqual(diag["name_gradient"], metrics.diagnostics(b)["name_gradient"])
        blurred = a.filter(ImageFilter.GaussianBlur(1.25))
        self.assertGreater(metrics.pair_metrics(a, blurred)["loss"], 0)
        self.assertNotEqual(diag["va_alpha_y"], metrics.diagnostics(blurred)["va_alpha_y"])

    def test_invalid_output(self):
        with self.assertRaises(ValueError):
            metrics.geometry(Image.new("RGBA", (256, 128)))
        with self.assertRaises(ValueError):
            metrics.check_output(self.plate(top=0))
        collision = self.plate()
        ImageDraw.Draw(collision).rectangle((100, 53, 105, 90), fill="white")
        self.assertIn("unavailable", metrics.diagnostics(collision))
        with self.assertRaises(ValueError):
            metrics.check_output(collision)


@unittest.skipUnless(typ.PIL_AVAILABLE, "Pillow required")
class TestExperiment(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.config = QuriaConfig(config_path=self.root / "config.json")

    def test_unsafe_work_root(self):
        self.config.outputs.active_en_dir = str(self.root / "active")
        self.config.outputs.work_dir = str(self.config.active_en_path_for("name") / "Manual")
        with self.assertRaises(ProtectedPathError):
            cal.run_calibration(self.config)

    def test_fallback_and_override(self):
        missing = self.root / "gone.ttf"
        p = typ.NameRenderProfile(str(missing), "missing")
        override = self.root / "override.ttf"
        override.write_bytes(b"override")
        with patch.object(typ, "resolve_draft_font", return_value=override):
            self.assertEqual(typ.resolve_name_profile(p), (override, None, "FALLBACK_ROUND6A"))
        self.assertEqual(typ.resolve_name_profile(p, override), (override, None, "OVERRIDE_ROUND6A"))
        with self.assertRaises(FileNotFoundError):
            typ.resolve_name_profile(p, missing)
        compatible = typ.NameRenderProfile(str(override), sha256_file(override))
        self.assertEqual(typ.resolve_name_profile(compatible, override)[2], "CALIBRATED")

    def test_render_default_and_both_styles(self):
        font = typ.resolve_draft_font()
        if not font:
            self.skipTest("No Bold font")
        p = typ.NameRenderProfile(str(font), sha256_file(font), adjust_gradients=True)
        legacy, fallback = self.root / "a.png", self.root / "b.png"
        typ.render_draft_png("Yui", 256, 128, "PINK", font, legacy, "Risa Taneda")
        bad = typ.NameRenderProfile(str(self.root / "other.ttf"), "wrong")
        with self.assertWarnsRegex(RuntimeWarning, "OVERRIDE_ROUND6A"):
            typ.render_draft_png("Yui", 256, 128, "PINK", font, fallback, "Risa Taneda", profile=bad)
        self.assertEqual(legacy.read_bytes(), fallback.read_bytes())
        for name, width, style, va in (("Yui", 256, "PINK", "Nao Tōyama"),
                                       ("Maho (GuP)", 512, "GOLDEN", "Rie Tanaka")):
            typ.render_draft_png(name, width, 128, style, font, fallback, va, profile=p)
            result = cal._read(fallback)
            self.assertEqual(result.size, (width, 128))
            metrics.check_output(result)
        with patch.object(typ, "find_missing_glyphs", return_value=["X"]):
            with self.assertRaises(ValueError):
                typ.render_draft_png("X", 256, 128, "PINK", font, fallback, "VA", profile=p)

    def test_grid_is_fixed_and_deduplicated(self):
        fonts = [self.root / str(n) for n in range(4)]
        for f in fonts:
            f.write_text(f.name, encoding="utf-8")
        self.assertEqual(len(cal.grid(fonts)), 72)
        self.assertEqual(cal.grid([fonts[0]]), cal.grid([fonts[0], fonts[0]]))

    def test_inventory_conflicts_duplicates_and_overlap(self):
        def row(i, name, digest):
            return dict(id=i, display_name=name, voice_en="VA " + name, status="RENDERED",
                        dimensions="256x128", target_style="PINK",
                        reference_sha256=digest, candidate_sha256=str(i))
        rows = {i: row(i, "Clean", str(i)) for i in cal.CLEAN}
        rows.update({1: row(1, "A", "abc"), 2: row(2, "A", "abc"),
                     3: row(3, "B", "def"), 4: row(4, "C", "def"),
                     5: row(5, "Clean", "ghi")})
        with patch.object(cal, "_problem", return_value=""):
            inventory = cal.inventory(self.root, rows, set())
        self.assertEqual([r["reason"] for r in inventory[:5]], [
            "REGRESSION", "DUPLICATE_OF_1", "CONFLICTING_LABELS",
            "CONFLICTING_LABELS", "REPEATED_IDENTITY"])

    def test_frozen_session_resume_and_failed_verdict(self):
        run = self.root / "archive"
        (run / "Original").mkdir(parents=True)
        (run / "Generated").mkdir()
        font = self.root / "fixture.ttf"
        font.write_bytes(b"fixture")
        meta = run / "run.json"
        meta.write_text(json.dumps({"font": str(font), "font_sha256": sha256_file(font)}))
        records = []
        for n, tid in enumerate((*cal.CLEAN, 2001, 2002)):
            name = ("Yui", "Hiyori", "Tsumugi", "Yui", "Hiyori", "Kokkoro", "A", "B")[n]
            style = "PINK" if n in (0, 1, 2, 6) else "GOLDEN"
            filename = f"chara_name_{tid}.png"
            image = TestMeasurements.plate(width=91 + n)
            if n == 7:
                image = image.resize((512, 128), Image.Resampling.NEAREST)
            for folder in ("Original", "Generated"):
                image.save(run / folder / filename)
            digest = sha256_file(run / "Original" / filename)
            records.append(dict(texture_id=tid, run_id=cal.RUN, filename=filename, status="RENDERED",
                                display_name=name, voice_en="VA " + name, target_style=style,
                                reference_palette=style, dimensions=f"{image.width}x128",
                                reference_sha256=digest, candidate_sha256=digest))
        manifest = run / "qc_manifest.csv"
        with manifest.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=records[0])
            writer.writeheader()
            writer.writerows(records)
        original_manifest = sha256_file(manifest)

        def fake_render(text, width, height, style, path, dest, va, *, profile):
            dest.write_bytes((run / "Original" / dest.name).read_bytes())

        grid = cal.grid([font])
        with (patch.object(cal, "MANIFEST_HASH", original_manifest),
              patch.object(cal, "META_HASH", sha256_file(meta)),
              patch.object(cal, "_fonts", return_value=[font]),
              patch.object(cal, "grid", return_value={min(grid): grid[min(grid)]}),
              patch.object(cal, "render_draft_png", side_effect=fake_render) as render):
            root, verdict = cal.run_calibration(self.config, run)
            self.assertEqual(verdict, "FAILED_GATES")  # No improvement over perfect controls.
            self.assertEqual(render.call_count, 14)
            report = json.loads((root / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["regression"]["eligible"], 2)
            self.assertTrue((root / "review-4x.png").is_file())
            self.assertEqual(cal.run_calibration(self.config, run), (root, verdict))
            self.assertEqual(render.call_count, 14)
            (root / min(grid) / records[0]["filename"]).write_bytes(b"truncated")
            cal.run_calibration(self.config, run)
            self.assertEqual(render.call_count, 15)
            self.assertEqual(original_manifest, sha256_file(manifest))
            (run / "Original" / records[0]["filename"]).write_bytes(b"changed")
            with self.assertRaises(ValueError):
                cal.run_calibration(self.config, run)
