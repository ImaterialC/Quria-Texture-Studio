"""Offline Serif QC, glyph fallback, and configuration regressions."""

from __future__ import annotations

import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fixtures import populate_sample_workspace, write_solid_rgba_png
from quria.core.config import read_packaged_default
from quria.core.guards import snapshot_directory_hashes
from quria.core.recolor import PIL_AVAILABLE
from quria.core import typography
from quria.core.typography import FontSpec, find_missing_glyphs, render_text_mask_with_fallback
from quria.modules.serif.layout import render_serif_png, resolve_serif_font
from quria.modules.serif.qc import (
    ENTRY_PAIRED,
    ENTRY_SYNTHETIC,
    build_serif_qc,
    set_serif_qc_selection,
    write_serif_qc_contact_sheets,
)
from quria.core.validator import verify_serif_output

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover - guarded by skipUnless
    Image = None
    ImageDraw = None
    ImageFont = None


SYMBOLS = "★☆♪♡♥—~"


@unittest.skipUnless(PIL_AVAILABLE, "Pillow required for Serif QC")
class TestSerifQC(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.config = populate_sample_workspace(self.root)
        self.config.active_module = "serif"
        self.serif_root = self.config.active_en_path_for("serif")
        assert self.serif_root is not None
        self.serif_root.mkdir(parents=True, exist_ok=True)
        self.font = resolve_serif_font()
        if self.font is None:
            self.skipTest("No compatible Serif font installed")
        self.config.sources.serif_font_path = str(self.font)
        self.jp_dir = self.root / "serif_jp"
        self.jp_dir.mkdir()
        self.config.sources.jp_textures.local_path = str(self.jp_dir)
        self.official = self.serif_root / "Global/Pecorine/chara_serif_114301.png"
        self.jp = self.jp_dir / "chara_serif_114301.png"
        write_solid_rgba_png(self.official, 512, 64, (255, 40, 120, 255))
        write_solid_rgba_png(self.jp, 512, 64, (250, 120, 160, 255))
        self.dictionary = self.root / "serif.json"
        self.dictionary.write_text(json.dumps({"114301": {"en": "Official phrase", "jp": "公式"}}), encoding="utf-8")
        self.config.sources.serif_dictionary.local_path = str(self.dictionary)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _build(self, **kwargs):
        return build_serif_qc(
            self.config,
            {"jp_dir": self.jp_dir, "master_db": None, "serif_dict": self.dictionary},
            **kwargs,
        )

    def test_auto_per_glyph_fallback_renders_symbol_suite_and_explicit_empty_reports_missing(self) -> None:
        auto_missing = find_missing_glyphs(SYMBOLS, self.font, fallback_fonts=None)
        self.assertEqual(auto_missing, [])
        for symbol in SYMBOLS:
            mask, fonts, glyphs, missing = render_text_mask_with_fallback(
                symbol, self.font, 120, fallback_fonts=None
            )
            self.assertIsNotNone(mask.getbbox(), symbol)
            self.assertGreater(mask.getextrema()[1], 0, symbol)
            self.assertEqual(missing, [], symbol)
            self.assertEqual(bool(glyphs), bool(fonts), symbol)

        missing_font = self.font
        candidates = [
            Path("C:/Windows/Fonts/georgiab.ttf"),
            Path("C:/Windows/Fonts/timesbd.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"),
            Path("/usr/share/fonts/truetype/liberation2/LiberationSerif-Bold.ttf"),
        ]
        for candidate in candidates:
            if candidate.is_file() and "★" in find_missing_glyphs("★", candidate, fallback_fonts=()):
                missing_font = candidate
                break
        if "★" not in find_missing_glyphs("★", missing_font, fallback_fonts=()):
            self.skipTest("No installed test font missing U+2605")
        dst = self.config.work_path_for("serif") / "reports/Draft_Rendered/Pecorine/chara_serif_114301.png"
        meta = render_serif_png("★", 512, 64, missing_font, dst, fallback_fonts=())
        self.assertIn("★", meta["missing_glyphs"])
        row = {
            "filename": "chara_serif_114301.png", "unit_id": "114301", "variant": "base",
            "output_path": str(dst), "draft_rendered": "true", "bucket": "MISSING_MASTER",
            "dimension_action": meta["action"], "mapping_status": "MAPPED", "folder_name": "Pecorine",
            "scale_x": str(meta["scale_x"]), "resize_scale": str(meta["resize_scale"]),
            "height_ratio": str(meta["height_ratio"]), "limit_exceeded": str(meta["limit_exceeded"]),
            "problem": meta["problem"], "target_text_en": "★", "font_size": str(meta["font_size"]),
            "font_path": str(missing_font), "missing_glyphs": "★", "source_en_path": "",
        }
        with self.assertRaisesRegex(RuntimeError, "Missing glyph"):
            verify_serif_output(row, self.config.work_path_for("serif"), (512, 64), fallback_fonts=())

    def test_midstring_ornamental_fallback_preserves_following_text(self) -> None:
        text = "Magical swordswoman Shiny\u2605Tomo, at your service!"
        mask, _, glyphs, missing = render_text_mask_with_fallback(text, self.font, 120)
        prefix_mask, _, _, prefix_missing = render_text_mask_with_fallback(
            "Magical swordswoman Shiny\u2605", self.font, 120
        )

        self.assertEqual(missing, [])
        self.assertEqual(prefix_missing, [])
        self.assertIn("\u2605", glyphs)
        text_bbox = mask.getbbox()
        prefix_bbox = prefix_mask.getbbox()
        self.assertIsNotNone(text_bbox)
        self.assertIsNotNone(prefix_bbox)
        self.assertGreater(text_bbox[2], prefix_bbox[2])
        self.assertGreater(
            sum(1 for x in range(prefix_bbox[2], mask.width) for y in range(mask.height) if mask.getpixel((x, y))),
            0,
            "expected ink from the trailing text strictly to the right of the prefix bounding box",
        )

    def test_mixed_fallback_symbols_keep_text_runs_on_both_sides(self) -> None:
        symbols = "\u2605\u2606\u2661\u2665\u266a\u2014~"
        cases = [
            f"before {symbol} between {symbol} after"
            for symbol in symbols
        ] + [
            *(f"{symbol} leading text after" for symbol in symbols),
            *(f"before leading text {symbol}" for symbol in symbols),
            "\u2605 start \u2606 middle \u2661 end \u2665",
            "before \u2605 after \u2014 still after~",
        ]
        for text in cases:
            with self.subTest(text=text):
                mask, _, _, missing = render_text_mask_with_fallback(text, self.font, 120)
                self.assertEqual(missing, [])
                bbox = mask.getbbox()
                self.assertIsNotNone(bbox)
                self.assertGreater(bbox[2], bbox[0])
                self.assertGreater(mask.getextrema()[1], 0)

    def test_star_caption_fallback_runs_in_ui_and_serif_contact_sheet(self) -> None:
        candidates = [
            Path("C:/Windows/Fonts/arial.ttf"),
            Path("C:/Windows/Fonts/arialbd.ttf"),
            Path("C:/Windows/Fonts/times.ttf"),
            Path("C:/Windows/Fonts/georgiab.ttf"),
        ]
        ui_font_path = next(
            (p for p in candidates if p.is_file() and "\u2605" in find_missing_glyphs("\u2605", p, fallback_fonts=())),
            None,
        )
        if ui_font_path is None:
            self.skipTest("No installed UI font missing U+2605")

        ui_font = ImageFont.truetype(str(ui_font_path), size=12)
        if not any(typography.font_has_glyph(spec, "\u2605") for spec in typography.resolve_symbol_fallback_fonts(ui_font_path)):
            self.skipTest("No installed fallback font supports U+2605")

        image = Image.new("RGB", (240, 48), (20, 24, 32))
        draw = ImageDraw.Draw(image)
        rendered_masks = []

        def capture_render(*args, **kwargs):
            rendered = render_text_mask_with_fallback(*args, **kwargs)
            rendered_masks.append(rendered)
            return rendered

        with patch.object(typography, "render_text_mask_with_fallback", side_effect=capture_render) as renderer:
            typography.draw_ui_text_with_fallback(image, draw, (4, 4), "Caption \u2605", ui_font, (255, 255, 255))
            self.assertEqual(renderer.call_count, 1)
            self.assertEqual(renderer.call_args.args[0], "Caption \u2605")
            self.assertEqual(renderer.call_args.args[1], ui_font_path)
            self.assertEqual(rendered_masks[0][3], [])
            self.assertNotEqual(image.tobytes(), bytes((20, 24, 32)) * image.width * image.height)

        self.dictionary.write_text(
            json.dumps({"114301": {"en": "Caption \u2605", "jp": "公式"}}), encoding="utf-8"
        )
        rows = self._build().get("rows", [])
        row = next(r for r in rows if r.get("candidate_path"))
        row["en_text"] = "Caption \u2605"
        sheets_dir = self.root / "serif-qc-caption-sheets"
        rendered_masks.clear()
        with patch.object(typography, "render_text_mask_with_fallback", side_effect=capture_render) as renderer:
            with patch("quria.modules.serif.qc._load_ui_font", return_value=ui_font):
                sheets = write_serif_qc_contact_sheets([row], sheets_dir)
        self.assertTrue(sheets)
        self.assertTrue(sheets[0].is_file())
        self.assertGreater(renderer.call_count, 0)
        self.assertTrue(any(call.args[0] == "Caption \u2605" for call in renderer.call_args_list))
        self.assertTrue(all(result[3] == [] for result in rendered_masks))

    def test_paired_and_dictionary_only_synthetic_entries_and_reference_dimension_mismatch(self) -> None:
        # A second official asset deliberately differs in size from its JP source.
        mismatch_ref = self.serif_root / "Global/Pecorine/chara_serif_114302.png"
        mismatch_jp = self.jp_dir / "chara_serif_114302.png"
        write_solid_rgba_png(mismatch_ref, 512, 128, (255, 30, 90, 255))
        write_solid_rgba_png(mismatch_jp, 512, 64, (250, 120, 160, 255))
        data = {"114301": {"en": "Official phrase", "jp": "公式"},
                "114302": {"en": "Different dimensions", "jp": "寸法"},
                "114304": {"en": "Dictionary phrase", "jp": "辞書四"},
                "700001": {"en": "Dictionary only phrase", "jp": "辞書"}}
        self.dictionary.write_text(json.dumps(data), encoding="utf-8")
        result = self._build(qc_ids=["114301", "114302", "700001"])
        by_id = {r["unit_id"]: r for r in result["rows"] if r["unit_id"]}
        self.assertEqual(by_id["114301"]["entry_kind"], ENTRY_PAIRED)
        self.assertEqual(by_id["700001"]["entry_kind"], ENTRY_SYNTHETIC)
        self.assertEqual(by_id["700001"]["status"], "SYNTHETIC_BENCHMARK")
        self.assertEqual(by_id["114302"]["dimensions"], "512x64")
        self.assertEqual(by_id["114302"]["metrics_note"], "REF_DIM_MISMATCH (512x128 vs 512x64)")

    def test_text_source_precedence_and_template_sort_order(self) -> None:
        # Verify all four tiers: override > file sample > dictionary > packaged sample.
        overrides = self.root / "serif_overrides.json"
        overrides.write_text(json.dumps({"114301": {"en": "Override phrase", "jp": "上書き"}}), encoding="utf-8")
        self.config.sources.serif_overrides = str(overrides)
        samples = self.root / "samples.json"
        samples.write_text(json.dumps({"real_references": {"114301": {"en": "Sample phrase", "jp": "標本"},
                                       "114303": {"en": "Custom phrase", "jp": "標本二"}},
                                       "synthetic_probes": []}), encoding="utf-8")
        self.dictionary.write_text(json.dumps({"114301": {"en": "Dictionary phrase", "jp": "辞書一"},
                                               "114304": {"en": "Dictionary phrase", "jp": "辞書四"}}), encoding="utf-8")
        for uid in (114303, 114304, 114305):
            write_solid_rgba_png(self.serif_root / f"Global/Pecorine/chara_serif_{uid}.png", 1024, 64, (255, 30, 90, 255))
            write_solid_rgba_png(self.jp_dir / f"chara_serif_{uid}.png", 1024, 64, (250, 120, 160, 255))
        builtin = {"real_references": {"114305": {"en": "Packaged phrase", "jp": "標本三"}}, "synthetic_probes": []}
        from unittest.mock import patch
        with patch("quria.modules.serif.qc.read_packaged_default", return_value=json.dumps(builtin)):
            result = self._build(qc_samples_path=samples, qc_ids=["114301", "114303", "114304", "114305"])
        by_id = {r["unit_id"]: r for r in result["rows"] if r["unit_id"]}
        self.assertEqual(by_id["114301"]["en_text"], "Override phrase")
        self.assertEqual(by_id["114303"]["en_text"], "Custom phrase")
        self.assertEqual(by_id["114304"]["en_text"], "Dictionary phrase")
        self.assertEqual(by_id["114305"]["en_text"], "Packaged phrase")

        # Unpaired entries rank clean 512x64, then 1024x64, ahead of mismatched/two-line rows.
        write_solid_rgba_png(self.serif_root / "Global/Pecorine/chara_serif_114306.png", 512, 64, (255, 30, 90, 255))
        write_solid_rgba_png(self.serif_root / "Global/Pecorine/chara_serif_114307.png", 1024, 64, (255, 30, 90, 255))
        result = self._build(include_unpaired=False, qc_ids=["114301"])
        with (result["template"]).open(encoding="utf-8-sig", newline="") as stream:
            template_rows = list(csv.DictReader(stream))
        top = template_rows[:2]
        self.assertEqual([r["en_dimensions"] for r in top], ["512x64", "1024x64"])
        self.assertTrue(all(r["suspected_two_line"] == "False" for r in top), top)
        self.assertIn("114306", {r["unit_id"] for r in template_rows})
        self.assertIn("114307", {r["unit_id"] for r in template_rows})

    def test_html_modes_selection_contact_sheet_and_protected_provenance(self) -> None:
        protected = {}
        for folder in ("Global", "Crunchyroll", "Manual", "Re_Fit", "Re_Image"):
            path = self.serif_root / folder / "sentinel.bin"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((folder + "-preserve").encode())
            protected[folder] = snapshot_directory_hashes(path.parent)
        result = self._build()
        html = result["gallery"].read_text(encoding="utf-8")
        self.assertNotIn("data:image/png;base64,", html)
        self.assertIn("runs/", html)
        self.assertTrue(result["sheets"])
        with Image.open(result["sheets"][0]) as sheet:
            # Contact sheet keeps each 512x64 strip at native resolution.
            self.assertEqual(sheet.width, 1084)
            with Image.open(result["rows"][0]["reference_snapshot"]) as reference:
                # The 512-pixel official strip is centered in the 1024-pixel contact slot unchanged.
                self.assertEqual(sheet.getpixel((286, 212)), reference.convert("RGB").getpixel((256, 32)))
        run_dir = result["run_dir"]
        archived_hashes = {p.relative_to(run_dir).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in run_dir.rglob("*") if p.is_file()}
        embedded = self._build(embed_images=True)
        self.assertIn("data:image/png;base64,", embedded["gallery"].read_text(encoding="utf-8"))
        set_serif_qc_selection(self.config, "114301", "PROPOSE_QURIA", embed_images=True)
        self.assertIn("data:image/png;base64,", result["gallery"].read_text(encoding="utf-8"))
        regenerated = self._build(embed_images=True)
        selected = next(r for r in regenerated["rows"] if r["qc_key"] == "114301")
        self.assertEqual(selected["selection"], "PROPOSE_QURIA")
        with (result["manifest"]).open(encoding="utf-8-sig", newline="") as stream:
            row = next(csv.DictReader(stream))
        self.assertEqual(row["selection"], "PROPOSE_QURIA")
        with (result["manifest"].parent / "selections.csv").open(encoding="utf-8", newline="") as stream:
            choices = list(csv.DictReader(stream))
        self.assertEqual(choices[0]["selection"], "PROPOSE_QURIA")
        set_serif_qc_selection(self.config, "114301", "KEEP")
        with (result["manifest"].parent / "selections.csv").open(encoding="utf-8", newline="") as stream:
            choices = list(csv.DictReader(stream))
        self.assertEqual(choices[0]["selection"], "KEEP")
        after = {p.relative_to(run_dir).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in run_dir.rglob("*") if p.is_file()}
        self.assertEqual(archived_hashes, after)
        for folder in protected:
            path = self.serif_root / folder
            self.assertEqual(snapshot_directory_hashes(path), protected[folder])

    def test_independent_serif_font_precedence_and_default_schema_parity(self) -> None:
        name_font = self.root / "name-font.ttf"
        serif_font = self.root / "independent-serif-font.ttf"
        self.config.sources.font_path = str(name_font)
        self.config.sources.serif_font_path = str(serif_font)
        self.assertEqual(self.config.serif_font_file_path, serif_font)
        self.config.sources.serif_font_path = ""
        self.assertEqual(self.config.serif_font_file_path, name_font)
        self.config.sources.font_path = ""
        self.assertEqual(self.config.serif_font_file_path, None)
        self.assertEqual(resolve_serif_font(self.config.serif_font_file_path), resolve_serif_font())
        default = json.loads(read_packaged_default("default_config.json"))
        example = json.loads((Path(__file__).resolve().parents[1] / "config.example.json").read_text(encoding="utf-8"))
        for key in ("serif_font_path", "serif_qc_samples"):
            self.assertIn(key, default["sources"])
            self.assertIn(key, example["sources"])
            self.assertEqual(type(default["sources"][key]), type(example["sources"][key]))


if __name__ == "__main__":
    unittest.main()
