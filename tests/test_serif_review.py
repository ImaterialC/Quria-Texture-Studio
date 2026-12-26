"""Review transformations, correction holds and browser CSV round trips."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
import test_serif_dimensions as helpers
from quria.modules.serif.dimensions import review_transform, measure
from quria.core.gallery import render_gallery_html
from quria.modules.serif.text_resolver import add_serif_override, _parse_csv_serif_dictionary


banner = helpers.banner


def test_unwrap_pixels_and_limits():
    im = Image.new("RGBA", (256, 64))
    im.paste((250, 100, 120, 220), (4, 3, 100, 23))
    im.paste((255, 125, 140, 255), (10, 35, 110, 55))
    out, action, scale = review_transform(im, (256, 32))
    assert action == "TWO_LINE_UNWRAPPED" and scale >= 0.10
    helpers.assert_nonempty_canvas_fit(out, (256, 32))
    squeezed, action, scale = review_transform(im, (128, 32))
    assert action == "TWO_LINE_UNWRAPPED" and scale >= 0.10
    helpers.assert_nonempty_canvas_fit(squeezed, (128, 32))
    assert review_transform(im, (100, 32))[1] == "TWO_LINE_UNWRAPPED"
    assert review_transform(im, (50, 32))[1] == "TWO_LINE_UNWRAPPED"
    assert review_transform(im, (256, 19))[0] is not None
    # A touching bridge cannot be removed to fabricate a clean split.
    im.paste("white", (45, 23, 48, 35))
    bridged, bridged_action, _ = review_transform(im, (256, 32))
    assert bridged is not None and bridged_action != "TWO_LINE_UNWRAPPED"


def test_residue_review_preserves_antialias():
    im = Image.new("RGBA", (1024, 32))
    im.paste("white", (300, 4, 700, 28))
    im.putpixel((1, 15), (255, 100, 120, 8))
    assert measure(im, (512, 32)).action == "SQUEEZE"
    out, action, scale = review_transform(im, (512, 32))
    assert action == "EDGE_CLEANED" and 0.10 <= scale < 1
    helpers.assert_nonempty_canvas_fit(out, (512, 32))
    assert im.getpixel((1, 15))[3] == 8
    # Connected faint antialiasing remains part of the retained ink.
    im = Image.new("RGBA", (512, 32))
    im.paste("white", (4, 4, 500, 28))
    im.paste((255, 100, 120, 8), (3, 4, 4, 28))
    assert review_transform(im, (512, 32))[0] is not None



def test_serif_gallery_source_reference_output_order_and_details():
    with TemporaryDirectory() as temp:
        root = Path(temp)
        jp = banner(root / "jp.png", (256, 64), (10, 10, 200, 40))
        source = banner(root / "source.png", (512, 64), (10, 10, 400, 40))
        staged = banner(root / "staged.png", (256, 64), (2, 10, 252, 40))
        page = root / "gallery.html"
        item = {
            "bucket": "SPECIAL_STYLE_REVIEW",
            "texture_id": "1058",
            "unit_id": "105801",
            "variant": "base",
            "variant_label": "Base",
            "filename": "chara_serif_105801.png",
            "unit_name": "Test Character",
            "unit_name_jp": "テスト",
            "folder_name": "Unit Folder",
            "target_style": "PINK",
            "jp_dimensions": "256x64",
            "en_dimensions": "512x64",
            "voice_en": "Voice Artist",
            "mapping_status": "TWO_LINE",
            "problem": "TWO_LINE_UNWRAPPED",
            "proposal": "Review transformed artwork for Re_Image promotion.",
            "dimension_action": "TWO_LINE_UNWRAPPED",
            "suspected_two_line": "true",
            "scale_x": "0.5",
            "scale_x_percent": "50.0%",
            "resize_scale": "2.0",
            "resize_percent": "200.0%",
            "height_ratio": "1.0",
            "height_ratio_percent": "100.0%",
            "limit_exceeded": "false",
            "jp_path": str(jp),
            "source_en_path": str(source),
            "en_source_label": "Patch — Root Manual (Alpha/Serif/)",
            "active_en_path": str(root / "Alpha/Serif/Global/chara_serif_105801.png"),
            "output_path": str(staged),
            "target_text_en": "Verified translation",
            "source_text_jp": "JP source",
            "ink_bbox": "(10, 10, 400, 40)",
            "visible_ink_bbox": "(10, 10, 400, 40)",
            "reason": "TWO_LINE_UNWRAPPED from Crunchyroll/chara_serif_105801.png.",
        }
        render_gallery_html([item], page, module_label="Serif")
        rendered = page.read_text(encoding="utf-8")
        jp_at = rendered.index("JP Datamine (256x64)")
        reference_at = rendered.index("EN Reference — Patch — Root Manual (Alpha/Serif/) (512x64)")
        staged_at = rendered.index("Staged Output — Unwrapped 1-Line (256x64) · Squash 50.0% · Resize 200.0%")
        assert jp_at < reference_at < staged_at
        assert 'title="Local only — no repository URL">Repo</button>' in rendered
        assert "navigator.clipboard.writeText" in rendered
        assert "document.execCommand('copy')" in rendered
        assert "Copied" in rendered
        assert "Style: PINK" not in rendered
        assert "JP Size:" not in rendered and "EN Size:" not in rendered
        assert "Recommended budget" not in rendered
        assert '<details class="serif-technical">' in rendered
        assert "<summary>ⓘ Technical details</summary>" in rendered
        assert "Raw ink bounds" in rendered and "Visible ink bounds" in rendered
        assert "Active in Patch" in rendered and "Source Path" in rendered
        assert "Folder" in rendered and "Voice Artist" in rendered
        assert '<details class="serif-override">' in rendered
        toolbar_start = rendered.index('<div class="toolbar">')
        toolbar_end = rendered.index("</div>", toolbar_start)
        assert toolbar_start < rendered.index('id="serif-export"') < toolbar_end

        unmapped = dict(
            item,
            bucket="UNMAPPED_TEXT",
            unit_id="105802",
            filename="chara_serif_105802.png",
            mapping_status="UNMAPPED_TEXT",
            problem="UNMAPPED_TEXT",
            dimension_action="",
            output_path="",
            source_en_path="",
            en_source_label="",
            en_dimensions="",
            active_en_path="",
            target_text_en="",
        )
        render_gallery_html([item, unmapped], page, module_label="Serif")
        cards = re.findall(r'<article class="card".*?</article>', page.read_text(encoding="utf-8"), re.S)
        assert len(cards) == 2
        assert '<details class="serif-override">' in cards[0]
        assert '<details class="serif-override">' not in cards[1]
        assert '<div class="serif-composer"' in cards[1]


def test_serif_gallery_four_slot_comparison_and_existing_badge():
    with TemporaryDirectory() as temp:
        root = Path(temp)
        jp = banner(root / "jp.png", (512, 64), (10, 10, 490, 50))
        ref = banner(root / "Crunchyroll/chara_serif_105801.png", (256, 64), (10, 10, 240, 50))
        existing = banner(root / "Global/Pecorine/chara_serif_105801.png", (512, 64), (20, 10, 480, 50))
        staged = banner(root / "Staged_Exact_Match/Pecorine/chara_serif_105801.png", (512, 64), (128, 10, 384, 50))
        page = root / "gallery.html"
        items = [
            {
                "bucket": "EXACT_MATCH",
                "texture_id": "1058",
                "unit_id": "105801",
                "variant": "base",
                "variant_label": "Gacha Get",
                "filename": "chara_serif_105801.png",
                "unit_name": "Pecorine",
                "unit_name_jp": "ペコリーヌ",
                "folder_name": "Pecorine",
                "target_style": "PINK",
                "jp_dimensions": "512x64",
                "en_dimensions": "256x64",
                "dimension_action": "PAD",
                "padded": "true",
                "scale_x": "1.0",
                "resize_scale": "1.0",
                "height_ratio": "1.0",
                "jp_path": str(jp),
                "jp_local_path": str(jp),
                "reference_path": str(ref),
                "reference_local_path": str(ref),
                "reference_label": "Patch — Crunchyroll/ (Legacy Fallback)",
                "reference_dimensions": "256x64",
                "source_en_path": str(ref),
                "source_en_local_path": str(ref),
                "en_source_label": "Patch — Crunchyroll/ (Legacy Fallback)",
                "active_en_path": str(existing),
                "active_en_local_path": str(existing),
                "active_en_label": "Patch — Global/ (Installed)",
                "active_en_dimensions": "512x64",
                "output_path": str(staged),
                "output_local_path": str(staged),
            },
            {
                "bucket": "EXACT_MATCH",
                "texture_id": "1059",
                "unit_id": "105901",
                "variant": "base",
                "filename": "chara_serif_105901.png",
                "jp_dimensions": "512x64",
                "en_dimensions": "512x64",
                "dimension_action": "EXACT",
                "scale_x": "1.0",
                "resize_scale": "1.0",
                "height_ratio": "1.0",
                "jp_path": str(jp),
                "reference_path": str(existing),
                "reference_label": "Patch — Global/ (Installed)",
                "reference_dimensions": "512x64",
                "source_en_path": str(existing),
                "active_en_path": str(existing),
                "active_en_label": "Patch — Global/ (Installed)",
                "active_en_dimensions": "512x64",
                "output_path": str(staged),
            },
        ]
        render_gallery_html(items, page, module_label="Serif")
        rendered = page.read_text(encoding="utf-8")
        assert '<button data-filter="EXISTING">Existing (2)</button>' in rendered
        assert '<button data-filter="EXACT_MATCH">Exact Match (2)</button>' in rendered
        assert 'data-existing="1"' in rendered

        cards = re.findall(r'<article class="card".*?</article>', rendered, re.S)
        assert len(cards) == 2
        # Card 0: all 4 slots in strict order
        s1 = cards[0].index("JP Datamine (512x64)")
        s2 = cards[0].index("Global Datamine — Patch — Crunchyroll/ (Legacy Fallback) (256x64)")
        s3 = cards[0].index("Existing — Patch — Global/ (Installed) (512x64)")
        s4 = cards[0].index("Product — Staged Output — Lossless Pad (512x64)")
        assert s1 < s2 < s3 < s4
        assert f'data-copy="{existing.resolve()}"' in cards[0]
        # Card 1: reference_path == active_en_path deduplicated cleanly (no Global Datamine duplicate)
        assert "Global Datamine —" not in cards[1]
        assert "Existing — Patch — Global/ (Installed) (512x64)" in cards[1]
        assert "Product — Staged Output — Exact (512x64)" in cards[1]


def test_validator_accepts_10_percent_review_and_rejects_below_floor():
    from quria.core.guards import sha256_file
    from quria.core.validator import verify_serif_output

    with TemporaryDirectory() as temp:
        root = Path(temp)
        source = banner(root / "chara_serif_105801.png", (1000, 32), (0, 4, 1000, 28))
        with Image.open(source) as image:
            expected, action, scale = review_transform(image.convert("RGBA"), (254, 32))
        assert action == "WIDTH_SQUEEZE" and 0.10 <= scale < 1.0
        work = root / "work"
        staged = work / "reports/Squeezed_Review/Unit" / source.name
        staged.parent.mkdir(parents=True)
        expected.save(staged)
        row = {
            "filename": source.name,
            "unit_id": "105801",
            "variant": "base",
            "bucket": "SPECIAL_STYLE_REVIEW",
            "draft_rendered": "false",
            "output_path": str(staged),
            "folder_name": "Unit",
            "mapping_status": "IMAGE_ONLY",
            "dimension_action": action,
            "scale_x": str(scale),
            "resize_scale": str(32 / 24),
            "height_ratio": "1.0",
            "limit_exceeded": "false",
            "problem": action,
            "source_en_path": str(source),
            "source_sha256": sha256_file(source),
            "output_sha256": sha256_file(staged),
        }
        verify_serif_output(row, work, (254, 32), (root,))
        row["scale_x"] = "0.099"
        with unittest.TestCase().assertRaisesRegex(RuntimeError, "Invalid Serif squash floor"):
            verify_serif_output(row, work, (254, 32), (root,))


class TestReviewWorkflow(unittest.TestCase):
    setUp = helpers.TestSerifDimensions.setUp
    run_offline = helpers.TestSerifDimensions.run_offline
    validate = helpers.TestSerifDimensions.validate
    def test_override_failure_removes_old_stitch(self):
        banner(self.legacy, (512, 64), (4, 5, 502, 26), (4, 33, 502, 60))
        old = self.run_offline()[self.legacy.name]
        old_path = old.output_path
        assert old.problem == "TWO_LINE_UNWRAPPED"
        add_serif_override(self.cfg.serif_overrides_path, 105801, "base", "W" * 2000)
        held = self.run_offline()[self.legacy.name]
        assert held.problem == "OVER_LIMIT_PROPOSAL"
        assert held.limit_exceeded and held.output_path is not None and held.output_path.is_file()
        assert not old_path.exists()
        self.validate()
        result = self.mod.promote(self.cfg, allow_network=False)
        assert self.legacy.name not in [p.name for p, _ in result.promoted_reimage]
        approved = self.mod.approve_single(self.cfg, held)
        assert approved.is_relative_to(self.en / "Re_Image")

    def test_gallery_csv_executes_and_imports(self):
        self.run_offline()
        page = self.reports["gallery"].read_text(encoding="utf-8")
        for label in ("EN Source / Reference", "Active in Patch", "Problem / Diagnosis",
                      "Proposal / Next Step", "Patch — Crunchyroll/ (Legacy Fallback)",
                      "Download Serif Translations CSV"):
            assert label in page
        assert "EN Size:" not in page
        assert "Style: PINK" not in page
        assert "Recommended budget" not in page
        assert '<details class="serif-technical">' in page
        node = shutil.which("node")
        if not node:
            self.skipTest("Node is needed to execute gallery JavaScript")
        script = re.search(r"<script>(.*?)</script>", page, re.S)[1]
        en = 'Ready, "go"!'
        # Execute the shipped browser script with a minimal DOM and download API.
        harness = """
const card = {dataset:{filename:'chara_serif_105801_05.png',unit:'105801',variant:'05'},
querySelector: selector => ({value: selector === '.serif-en' ? 'Ready, "go"!' : '準備'})};
let click, blob;
global.document = {
querySelectorAll: selector => selector === '.serif-composer' ? [card] : [],
getElementById: id => ({addEventListener: (event, fn) => {if(id === 'serif-export') click=fn;}}),
addEventListener: (event, fn) => {},
createElement: () => ({click(){}})};
global.URL = {createObjectURL: value => {blob=value;return 'test';},revokeObjectURL(){}};
global.setTimeout = fn => fn();
"""
        result = subprocess.run([node, "-e", harness + script +
                                 "\nclick();blob.text().then(text=>process.stdout.write(text));"],
                                capture_output=True, text=True, encoding="utf-8", check=True)
        path = self.root / "translations.csv"
        path.write_text(result.stdout, encoding="utf-8")
        entries, _ = _parse_csv_serif_dictionary(path)
        assert entries[(105801, "05")] == (en, "準備")
        self.cfg.sources.serif_dictionary.local_path = str(path)
        draft = self.run_offline()[self.variant]
        assert draft.draft_rendered and draft.target_text_en == en

    def test_review_cannot_be_relabelled_lossless(self):
        from quria.core.validator import read_manifest, verify_serif_output
        banner(self.legacy, (512, 64), (4, 5, 502, 26), (4, 33, 502, 60))
        self.run_offline()
        rows = read_manifest(self.work / "reports/manifest.csv")
        row = next(r for r in rows if r["filename"] == self.legacy.name)
        verify_serif_output(row, self.work, (512, 64), (self.en,))
        row["bucket"] = "EXACT_MATCH"
        fake = self.work / "Staged_Exact_Match" / row["folder_name"] / row["filename"]
        fake.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(row["output_path"], fake)
        row["output_path"] = str(fake)
        with self.assertRaises(RuntimeError):
            verify_serif_output(row, self.work, (512, 64), (self.en,))

    def test_dictionary_does_not_replace_successful_stitch(self):
        banner(self.legacy, (512, 64), (4, 5, 502, 26), (4, 33, 502, 60))
        path = self.root / "dictionary.csv"
        path.write_text("filename,en_text\n" + self.legacy.name + ",Replacement text\n", encoding="utf-8")
        self.cfg.sources.serif_dictionary.local_path = str(path)
        dec = self.run_offline()[self.legacy.name]
        assert dec.problem == "TWO_LINE_UNWRAPPED" and not dec.draft_rendered
        assert self.mod.approve_single(self.cfg, dec).is_relative_to(self.en / "Re_Fit")

    def test_cleaned_residue_routes_only_to_refit(self):
        im = Image.new("RGBA", (1024, 32))
        im.paste("white", (300, 4, 700, 28))
        im.putpixel((1, 15), (255, 100, 120, 8))
        im.save(self.legacy)
        original = self.legacy.read_bytes()
        dec = self.run_offline()[self.legacy.name]
        assert dec.problem == "EDGE_CLEANED"
        self.validate()
        result = self.mod.promote(self.cfg, apply_changes=True, allow_network=False)
        assert self.legacy.name in [p.name for _, p in result.promoted_refit]
        assert self.legacy.name not in [p.name for _, p in result.promoted_reimage]
        assert self.legacy.name not in [p.name for _, p in result.promoted_global]
        assert self.legacy.read_bytes() == original

    def test_validator_rejects_manual_and_root_sources_for_global_or_refit(self):
        from quria.core.guards import sha256_file
        from quria.core.validator import verify_serif_output

        for rel in ("chara_serif_105801.png", "Manual/chara_serif_105801.png"):
            src = banner(self.en / rel, (512, 64), (10, 4, 500, 60))
            staged = self.work / "Staged_Exact_Match/Pecorine" / src.name
            staged.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, staged)
            row = {
                "filename": src.name,
                "unit_id": "105801",
                "variant": "base",
                "bucket": "EXACT_MATCH",
                "draft_rendered": "false",
                "output_path": str(staged),
                "folder_name": "Pecorine",
                "mapping_status": "MAPPED",
                "dimension_action": "EXACT",
                "scale_x": "1.0",
                "resize_scale": "1.0",
                "height_ratio": "1.0",
                "limit_exceeded": "false",
                "source_en_path": str(src),
                "source_sha256": sha256_file(src),
                "output_sha256": sha256_file(staged),
            }
            with self.assertRaisesRegex(RuntimeError, "Non-official Serif source"):
                verify_serif_output(row, self.work, (512, 64), (self.en,), active_en_dir=self.en)
            src.unlink()
            staged.unlink()

    def test_lossless_original_takes_priority_over_cleanup(self):
        im = Image.new("RGBA", (512, 64))
        im.paste("white", (100, 4, 400, 28))
        im.putpixel((4, 15), (255, 100, 120, 8))
        im.save(self.legacy)
        dec = self.run_offline()[self.legacy.name]
        assert dec.problem == "EXACT_MATCH"
        assert dec.output_path.read_bytes() == self.legacy.read_bytes()
        self.validate()
