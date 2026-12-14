"""Review transformations, correction holds and browser CSV round trips."""
import re
import shutil
import subprocess
import unittest

from PIL import Image
import test_serif_dimensions as helpers
from quria.modules.serif.dimensions import review_transform, measure
from quria.modules.serif.text_resolver import add_serif_override, _parse_csv_serif_dictionary


banner = helpers.banner


def test_unwrap_pixels_and_limits():
    im = Image.new("RGBA", (256, 64))
    im.paste((250, 100, 120, 220), (4, 3, 100, 23))
    im.paste((255, 125, 140, 255), (10, 35, 110, 55))
    out, action, scale = review_transform(im, (256, 32))
    assert (action, scale) == ("TWO_LINE_UNWRAPPED", 1)
    assert out.getbbox() == (27, 6, 228, 26)
    assert out.getpixel((27, 6)) == im.getpixel((4, 3))
    assert out.getpixel((128, 6)) == im.getpixel((10, 35))
    squeezed, action, scale = review_transform(im, (128, 32))
    assert action == "TWO_LINE_UNWRAPPED" and .5 <= scale < .7
    assert squeezed.height == 32
    assert review_transform(im, (100, 32))[1] == "WIDTH_OVERFLOW"
    assert review_transform(im, (256, 19))[1] == "HEIGHT_OVERFLOW"
    # A touching bridge cannot be removed to fabricate a clean split.
    im.paste("white", (45, 23, 48, 35))
    assert review_transform(im, (256, 32))[0] is None


def test_residue_review_preserves_antialias():
    im = Image.new("RGBA", (1024, 32))
    im.paste("white", (300, 4, 700, 28))
    im.putpixel((1, 15), (255, 100, 120, 8))
    assert measure(im, (512, 32)).action == "SQUEEZE"
    out, action, scale = review_transform(im, (512, 32))
    assert action == "EDGE_CLEANED" and scale == 1
    assert out.getbbox() == (56, 4, 456, 28)
    assert im.getpixel((1, 15))[3] == 8
    # Connected faint antialiasing remains part of the retained ink.
    im = Image.new("RGBA", (512, 32))
    im.paste("white", (4, 4, 500, 28))
    im.paste((255, 100, 120, 8), (3, 4, 4, 28))
    assert review_transform(im, (512, 32))[0] is None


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
        with self.assertRaises(RuntimeError):
            self.mod.promote(self.cfg, allow_network=False)
        held = self.run_offline()[self.legacy.name]
        assert held.problem == "TEXT_TOO_LONG"
        assert held.output_path is None and not old_path.exists()
        self.validate()
        result = self.mod.promote(self.cfg, allow_network=False)
        assert self.legacy.name not in [p.name for p, _ in result.promoted_reimage]

    def test_gallery_csv_executes_and_imports(self):
        self.run_offline()
        page = self.reports["gallery"].read_text(encoding="utf-8")
        for label in ("EN Source / Reference", "Active in Patch", "Problem / Diagnosis",
                      "Proposal / Next Step", "Patch — Crunchyroll/ (Legacy Fallback)",
                      "Download Serif Translations CSV"):
            assert label in page
        assert "EN Size: <code>" in page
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
        assert self.mod.approve_single(self.cfg, dec).is_relative_to(self.en / "Re_Image")

    def test_cleaned_residue_routes_only_to_reimage(self):
        im = Image.new("RGBA", (1024, 32))
        im.paste("white", (300, 4, 700, 28))
        im.putpixel((1, 15), (255, 100, 120, 8))
        im.save(self.legacy)
        original = self.legacy.read_bytes()
        dec = self.run_offline()[self.legacy.name]
        assert dec.problem == "EDGE_CLEANED"
        self.validate()
        result = self.mod.promote(self.cfg, apply_changes=True, allow_network=False)
        assert self.legacy.name in [p.name for _, p in result.promoted_reimage]
        assert self.legacy.name not in [p.name for _, p in result.promoted_global]
        assert self.legacy.read_bytes() == original

    def test_lossless_original_takes_priority_over_cleanup(self):
        im = Image.new("RGBA", (512, 64))
        im.paste("white", (100, 4, 400, 28))
        im.putpixel((4, 15), (255, 100, 120, 8))
        im.save(self.legacy)
        dec = self.run_offline()[self.legacy.name]
        assert dec.problem == "EXACT_MATCH"
        assert dec.output_path.read_bytes() == self.legacy.read_bytes()
        self.validate()
