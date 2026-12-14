"""Offline coverage for the zero-margin Serif fit waterfall and gallery provenance links."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from test_serif_module import _build_serif_workspace
from quria.core.gallery import render_gallery_html
from quria.modules.serif.dimensions import measure, review_transform_details
from quria.modules.serif.layout import render_serif_png, resolve_serif_font
from quria.modules.serif.module import SerifTextureModule, github_raw_url


def solid(path: Path, size: tuple[int, int], box: tuple[int, int, int, int] | None = None) -> Path:
    image = Image.new("RGBA", size)
    image.paste((255, 105, 125, 255), box or (0, 0, size[0], size[1]))
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path


def test_zero_margin_lossless_exact_and_horizontal_pad_promote_to_global():
    with TemporaryDirectory() as temp:
        root = Path(temp)
        cfg = _build_serif_workspace(root)
        en = cfg.active_en_path_for("serif")
        mod = SerifTextureModule()
        exact_src = solid(en / "Crunchyroll/chara_serif_105801.png", (512, 64))
        pad_src = solid(en / "Crunchyroll/chara_serif_105801_05.png", (256, 64), (0, 0, 256, 64))

        decisions = {d.filename: d for d in mod.run(cfg, allow_network=False).decisions}
        exact = decisions[exact_src.name]
        padded = decisions[pad_src.name]
        assert exact.dimension_action == "EXACT"
        assert exact.output_path.read_bytes() == exact_src.read_bytes()
        assert exact.output_path.is_relative_to(cfg.work_path_for("serif") / "Staged_Exact_Match")
        assert padded.dimension_action == "PAD"
        assert padded.output_path.is_relative_to(cfg.work_path_for("serif") / "Staged_Exact_Match")
        with Image.open(padded.output_path) as output:
            assert output.size == (512, 64)
            assert output.getchannel("A").getbbox() == (128, 0, 384, 64)
        mod.validate(cfg, check_git_clean=False, allow_network=False)
        exact_dest = mod.approve_single(cfg, exact)
        pad_dest = mod.approve_single(cfg, padded)
        assert exact_dest.is_relative_to(en / "Global")
        assert pad_dest.is_relative_to(en / "Global")
        assert exact_dest.read_bytes() == exact_src.read_bytes()


def test_existing_en_over_limit_proposal_is_reproduced_and_held_from_bulk_promote():
    with TemporaryDirectory() as temp:
        root = Path(temp)
        cfg = _build_serif_workspace(root)
        en = cfg.active_en_path_for("serif")
        source = solid(en / "Crunchyroll/chara_serif_105801.png", (6000, 32))
        mod = SerifTextureModule()
        decisions = {d.filename: d for d in mod.run(cfg, allow_network=False).decisions}
        decision = decisions[source.name]
        assert decision.problem == "OVER_LIMIT_PROPOSAL"
        assert decision.dimension_action == "OVER_LIMIT_PROPOSAL"
        assert decision.limit_exceeded is True
        assert decision.scale_x < 0.10
        assert decision.height_ratio == 0.50
        assert decision.output_path.is_file()
        assert decision.output_path.is_relative_to(cfg.work_path_for("serif") / "reports/Squeezed_Review")
        with Image.open(decision.output_path) as proposal:
            assert proposal.size == (512, 64)
            assert proposal.getchannel("A").getbbox() == (0, 16, 512, 48)
        mod.validate(cfg, check_git_clean=False, allow_network=False)
        bulk = mod.promote(cfg, apply_changes=True, allow_network=False)
        assert source.name not in [dest.name for _, dest in bulk.promoted_reimage]
        assert any(source.name in path.name and "OVER_LIMIT_PROPOSAL" in reason for path, reason in bulk.skipped)
        approved = mod.approve_single(cfg, decision)
        assert approved.is_relative_to(en / "Re_Image")
        assert not approved.is_relative_to(en / "Global")


def test_three_stage_waterfall_boundaries_and_over_limit_layout_proposal():
    # Stage 1: 512x32 ink becomes 1024x64 with 200% proportional height resize.
    stage1 = Image.new("RGBA", (512, 32), (255, 105, 125, 255))
    result1 = review_transform_details(stage1, (1024, 64))
    assert result1.action == "ENLARGED"
    assert result1.scale_x == 1.0
    assert result1.resize_scale == 2.0
    assert result1.height_ratio == 1.0
    assert result1.image is not None
    assert result1.image.getchannel("A").getbbox() == (0, 0, 1024, 64)

    # Stage 2 boundary: exactly 10x the target width retains 10% at full height.
    stage2 = Image.new("RGBA", (1000, 32), (255, 105, 125, 255))
    result2 = review_transform_details(stage2, (100, 32))
    assert result2.action == "WIDTH_SQUEEZE"
    assert result2.scale_x == 0.10
    assert result2.height_ratio == 1.0
    assert result2.resize_scale == 1.0
    assert result2.image is not None
    assert result2.image.getchannel("A").getbbox() == (0, 0, 100, 32)

    # Stage 3: 15x target width scales height to roughly 2/3 and squashes to 10%.
    stage3 = Image.new("RGBA", (1500, 32), (255, 105, 125, 255))
    result3 = review_transform_details(stage3, (100, 32))
    assert result3.action == "WIDTH_SQUEEZE"
    assert result3.scale_x == 0.10
    assert result3.height_ratio == 21 / 32
    assert result3.image is not None
    assert result3.image.getchannel("A").getbbox() == (0, 5, 100, 26)

    # At 20x width the height floor is reached; beyond it a red proposal is still rendered.
    stage3_floor = Image.new("RGBA", (2000, 32), (255, 105, 125, 255))
    floor = review_transform_details(stage3_floor, (100, 32))
    assert floor.scale_x == 0.10
    assert floor.height_ratio == 0.50
    assert not floor.limit_exceeded

    beyond = Image.new("RGBA", (2200, 32), (255, 105, 125, 255))
    proposal = review_transform_details(beyond, (100, 32))
    assert proposal.image is not None
    assert proposal.action == "OVER_LIMIT_PROPOSAL"
    assert proposal.limit_exceeded
    assert proposal.scale_x < 0.10
    assert proposal.height_ratio == 0.50
    assert proposal.image.getchannel("A").getbbox() == (0, 8, 100, 24)

    font = resolve_serif_font()
    assert font is not None
    with TemporaryDirectory() as temp:
        draft_path = Path(temp) / "over-limit-draft.png"
        draft = render_serif_png("W" * 1000, 100, 32, font, draft_path)
        assert draft_path.is_file()
        assert draft["action"] == "OVER_LIMIT_PROPOSAL"
        assert draft["limit_exceeded"] is True
        assert draft["scale_x"] < 0.10
        assert draft["height_ratio"] == 0.5


def test_github_raw_url_detection_is_offline_and_encodes_path_segments():
    with TemporaryDirectory() as temp:
        root = Path(temp) / "repo"
        git = root / ".git"
        git.mkdir(parents=True)
        (git / "HEAD").write_text("ref: refs/heads/feat/serif-module\n", encoding="utf-8")
        (git / "config").write_text(
            '[remote "origin"]\n\turl = git@github.com:ImaterialC/Quria-Texture-Studio.git\n',
            encoding="utf-8",
        )
        asset = root / "Alpha Serif" / "folder one" / "chara_serif_105801.png"
        asset.parent.mkdir(parents=True)
        asset.write_bytes(b"png")
        assert github_raw_url(asset) == (
            "https://raw.githubusercontent.com/ImaterialC/Quria-Texture-Studio/"
            "feat/serif-module/Alpha%20Serif/folder%20one/chara_serif_105801.png"
        )

        (git / "config").write_text(
            '[remote "origin"]\n\turl = https://github.com/owner/repository.git\n',
            encoding="utf-8",
        )
        assert github_raw_url(asset).startswith(
            "https://raw.githubusercontent.com/owner/repository/feat/serif-module/"
        )
        (git / "HEAD").write_text("deadbeef\n", encoding="utf-8")
        assert github_raw_url(asset) == ""


def test_serif_gallery_shows_metrics_copy_buttons_and_local_only_repo_states():
    with TemporaryDirectory() as temp:
        root = Path(temp)
        jp = solid(root / "jp.png", (512, 32))
        staged = solid(root / "staged.png", (1024, 64))
        repo_root = root / "repo"
        git = repo_root / ".git"
        git.mkdir(parents=True)
        (git / "HEAD").write_text("ref: refs/heads/feat/serif-module\n", encoding="utf-8")
        (git / "config").write_text(
            '[remote "origin"]\n\turl = https://github.com/owner/repository.git\n',
            encoding="utf-8",
        )
        source = solid(repo_root / "Alpha Serif" / "chara_serif_105801.png", (512, 32))
        raw = github_raw_url(source)
        page = root / "gallery.html"
        item = {
            "bucket": "SPECIAL_STYLE_REVIEW",
            "texture_id": "1058",
            "unit_id": "105801",
            "variant": "base",
            "filename": "chara_serif_105801.png",
            "jp_dimensions": "1024x64",
            "en_dimensions": "512x32",
            "jp_path": str(jp),
            "jp_local_path": str(jp),
            "jp_repo_url": "",
            "source_en_path": str(source),
            "source_en_local_path": str(source),
            "source_en_repo_url": raw,
            "en_source_label": "Crunchyroll",
            "output_path": str(staged),
            "output_local_path": str(staged),
            "output_repo_url": "",
            "dimension_action": "ENLARGED",
            "scale_x": "1.0",
            "scale_x_percent": "100.0%",
            "resize_scale": "2.0",
            "resize_percent": "200.0%",
            "height_ratio": "1.0",
            "height_ratio_percent": "100.0%",
            "limit_exceeded": "false",
            "problem": "ENLARGED",
            "mapping_status": "IMAGE_ONLY",
            "suspected_two_line": "false",
        }
        render_gallery_html([item], page, module_label="Serif")
        rendered = page.read_text(encoding="utf-8")
        assert "Staged Output — Enlarged (1024x64) · Squash 100.0% · Resize 200.0%" in rendered
        assert f'data-copy="{raw}" title="Copy GitHub raw URL">Repo</button>' in rendered
        assert f'data-copy="{jp.resolve()}" title="Copy local filesystem path">Local</button>' in rendered
        assert 'title="Local only — no repository URL">Repo</button>' in rendered
        assert "navigator.clipboard.writeText" in rendered
        assert "document.execCommand('copy')" in rendered
        assert "Copied" in rendered

        item.update({
            "draft_rendered": "true",
            "jp_dimensions": "512x32",
            "scale_x": "0.485",
            "resize_scale": "1.0",
            "height_ratio": "1.0",
            "dimension_action": "DRAFT_RENDERED",
        })
        render_gallery_html([item], page, module_label="Serif")
        rendered = page.read_text(encoding="utf-8")
        assert "Draft Rendered (512x32) · Squash 48.5% · Resize 100.0%" in rendered
