"""Offline tests for Round 6A 2D LUT recoloring, canvas padding, and typography/halo invariants."""

from __future__ import annotations

import colorsys
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fixtures import populate_sample_workspace
from quria.core.database import STYLE_GOLDEN, STYLE_PINK
from quria.core.recolor import PIL_AVAILABLE, read_png_dimensions
from quria.core.typography import (
    DRAFT_GOLDEN_FILL_STOPS,
    DRAFT_PINK_STROKE_L1_STOPS,
    render_draft_png,
    resolve_draft_font,
)
from quria.modules.name.module import NameTextureModule

if PIL_AVAILABLE:
    from PIL import Image, ImageFont


@unittest.skipUnless(PIL_AVAILABLE, "Pillow is not installed")
class TestRecolorAndTypography(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_2d_lut_recolor_and_padding_preserves_alpha_and_neutral_shadow(self) -> None:
        cfg = populate_sample_workspace(self.root, raw_jp_db=False)
        module = NameTextureModule()
        res = module.run(cfg, apply_stage=False, recolor=True, render_drafts=False, allow_network=False)
        by_id = {d.texture_id: d for d in res.decisions}

        akari = by_id[1152]
        akari_wide = by_id[1240]
        self.assertTrue(akari.recolored)
        self.assertTrue(akari_wide.recolored)
        assert akari.output_path is not None and akari_wide.output_path is not None

        with Image.open(akari.output_path) as out_img:
            rgba = out_img.convert("RGBA")
            hr, hg, hb, ha = rgba.getpixel((100, 35))
            self.assertEqual(ha, 255)
            self.assertGreaterEqual(hg, hb)
            mr, mg, mb, ma = rgba.getpixel((100, 60))
            self.assertEqual(ma, 255)
            mh, ms, _ = colorsys.rgb_to_hsv(mr / 255.0, mg / 255.0, mb / 255.0)
            self.assertTrue(20.0 <= mh * 360.0 <= 68.0)
            self.assertGreater(ms, 0.4)
            sr, sg, sb, sa = rgba.getpixel((100, 82))
            self.assertEqual(sa, 255)
            sh, _, _ = colorsys.rgb_to_hsv(sr / 255.0, sg / 255.0, sb / 255.0)
            self.assertTrue(15.0 <= sh * 360.0 <= 65.0)
            # Neutral drop shadow untouched
            self.assertEqual(rgba.getpixel((100, 95)), (72, 72, 72, 200))

        self.assertEqual(read_png_dimensions(akari_wide.output_path), (512, 128))
        with Image.open(akari_wide.output_path) as wide_img:
            w_rgba = wide_img.convert("RGBA")
            self.assertEqual(w_rgba.getpixel((10, 60))[3], 0)
            self.assertEqual(w_rgba.getpixel((500, 60))[3], 0)
            self.assertEqual(w_rgba.getpixel((128 + 100, 95)), (72, 72, 72, 200))

    def test_round6a_typography_macrons_zero_clipping_and_wide_halo(self) -> None:
        font_path = resolve_draft_font()
        if font_path is None:
            self.skipTest("No TrueType Bold font available on this system")

        font = ImageFont.truetype(str(font_path), 36)
        for macron, plain in (("Ō", "O"), ("ō", "o"), ("Ū", "U"), ("ū", "u")):
            self.assertNotEqual(tuple(font.getmask(macron)), tuple(font.getmask(plain)))

        def measure_solid_bands(png_path: Path) -> tuple[tuple[int, int, int, int], int, int, int, int, int]:
            with Image.open(png_path) as img:
                rgba = img.convert("RGBA")
                w, h = rgba.size
                bounds = rgba.getchannel("A").getbbox()
                assert bounds is not None
                pix = rgba.load()
                row_solid = [sum(1 for x in range(w) if pix[x, y][3] >= 140) for y in range(h)]
                mid = min(range(int(h * 0.50), int(h * 0.78)), key=lambda y: row_solid[y])
                l1_ys = [y for y in range(0, mid + 1) if row_solid[y] > 2]
                l2_ys = [y for y in range(mid, h) if row_solid[y] > 2]
                assert l1_ys and l2_ys
                return bounds, l1_ys[0], l1_ys[-1], l2_ys[0], l2_ys[-1], l2_ys[0] - l1_ys[-1] - 1

        cases = [
            ("miho_1392.png", "Miho", 256, 128, STYLE_PINK, "Mai Fuchigami", 12),
            ("misora_1182.png", "Misora", 256, 128, STYLE_GOLDEN, "Akari Kitō", 12),
            ("nea_1233.png", "Nea", 256, 128, STYLE_GOLDEN, "Azumi Waki", 12),
            ("anemone_1296.png", "Anemone", 256, 128, STYLE_GOLDEN, "Hina Tachibana", 12),
            ("vampy_1223.png", "Vampy", 256, 128, STYLE_GOLDEN, "Rie Kugimiya", 4),
            ("ranpha_1181.png", "Ranpha", 256, 128, STYLE_GOLDEN, "Sayaka Harada", 4),
            ("lyrael_1265.png", "Lyrael", 512, 128, STYLE_GOLDEN, "Maki Kawase", 4),
            ("nephi_1297.png", "Nephi Nela", 512, 128, STYLE_GOLDEN, "Rumi Ōkubo", 4),
            ("maho_1393.png", "Maho (GuP)", 512, 128, STYLE_GOLDEN, "Rie Tanaka", 12),
            ("erika_1394.png", "Erika", 512, 128, STYLE_GOLDEN, "Hitomi Nabatame", 12),
            (
                "trio_1808.png",
                "Misogi & Mimi & Kyouka",
                512,
                128,
                STYLE_GOLDEN,
                "Sumire Morohoshi, Rina Hidaka & Yui Ogura",
                4,
            ),
        ]

        l1_heights: dict[str, int] = {}
        for filename, text, w, h, style, va, min_gap_px in cases:
            out_path = self.root / "renders" / filename
            render_draft_png(
                text=text,
                width=w,
                height=h,
                style=style,
                font_path=font_path,
                dst_path=out_path,
                va_text=va,
            )
            bounds, l1_t, l1_b, l2_t, l2_b, gap_px = measure_solid_bands(out_path)
            left, top, right, bottom = bounds
            self.assertGreater(left, 0, f"{filename} clipped left: {bounds}")
            self.assertGreater(top, 0, f"{filename} clipped top: {bounds}")
            self.assertLess(right, w, f"{filename} clipped right: {bounds}")
            self.assertLess(bottom, h, f"{filename} clipped bottom: {bounds}")
            self.assertGreaterEqual(gap_px, min_gap_px, f"{filename} gap too tight: {gap_px}")
            l1_heights[filename] = l1_b - l1_t + 1

            with Image.open(out_path) as img:
                rgba = img.convert("RGBA")
                pix = rgba.load()
                l2_white_ys = [
                    y
                    for y in range(l2_t, l2_b + 1)
                    if any(
                        pix[x, y][0] >= 240 and pix[x, y][1] >= 240 and pix[x, y][2] >= 240 and pix[x, y][3] >= 220
                        for x in range(w)
                    )
                ]
                self.assertTrue(l2_white_ys, f"{filename} missing crisp white VA fill")
                l2_fill_h = l2_white_ys[-1] - l2_white_ys[0] + 1
                self.assertLessEqual(l2_fill_h / (l1_b - l1_t + 1), 0.46)

                halo_px = sum(
                    1
                    for y in range(64, h)
                    for x in range(w)
                    if pix[x, y][0] >= 230 and pix[x, y][1] >= 230 and pix[x, y][2] >= 230 and 15 <= pix[x, y][3] <= 210
                )
                self.assertGreater(halo_px, 200, f"{filename} missing wide white halo")

        self.assertGreaterEqual(l1_heights["anemone_1296.png"], 50)
        self.assertGreaterEqual(DRAFT_PINK_STROKE_L1_STOPS[-1][1][0], 195)
        self.assertGreaterEqual(DRAFT_GOLDEN_FILL_STOPS[2][1][2], 135)

        # Single-line (no VA) zero clipping
        single_path = self.root / "renders/single.png"
        render_draft_png("Miho", 256, 128, STYLE_PINK, font_path, single_path, va_text="")
        with Image.open(single_path) as img:
            b = img.convert("RGBA").getchannel("A").getbbox()
            assert b is not None
            self.assertGreater(b[0], 0)
            self.assertGreater(b[1], 0)
            self.assertLess(b[2], 256)
            self.assertLess(b[3], 128)


if __name__ == "__main__":
    unittest.main()
