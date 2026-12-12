"""Offline tests for canonical x.y.z versioning, post-merge auto-bump script, and governance."""

from __future__ import annotations

import importlib.util
import io
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import quria
from quria.cli.main import main as cli_main
from quria.core.gallery import render_gallery_html
from quria.version import VERSION, bump_patch, parse_version, validate_version


def _load_bump_script():
    script_path = ROOT / ".github" / "scripts" / "bump_version.py"
    spec = importlib.util.spec_from_file_location("quria_bump_version", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestVersioningAndGovernance(unittest.TestCase):
    def test_canonical_version_validation_and_patch_bump(self) -> None:
        self.assertEqual(quria.__version__, VERSION)
        self.assertEqual(quria.VERSION, VERSION)
        major, minor, patch = parse_version(VERSION)
        self.assertGreaterEqual(major, 0)
        self.assertGreaterEqual(minor, 0)
        self.assertGreaterEqual(patch, 0)
        self.assertEqual(validate_version(VERSION), VERSION)

        self.assertEqual(bump_patch("0.1.0"), "0.1.1")
        self.assertEqual(bump_patch("1.2.99"), "1.2.100")

        for bad in ("0.1", "01.0.0", "0.01.0", "0.1.00", "0.1.0-alpha", "v0.1.0", ""):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    parse_version(bad)

    def test_pyproject_uses_dynamic_canonical_version(self) -> None:
        pyproject_text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        if sys.version_info >= (3, 11):
            import tomllib

            data = tomllib.loads(pyproject_text)
            self.assertIn("version", data["project"]["dynamic"])
            self.assertNotIn("version", data["project"])
            self.assertEqual(
                data["tool"]["setuptools"]["dynamic"]["version"]["attr"],
                "quria.version.VERSION",
            )
        else:
            self.assertIn('dynamic = ["version"]', pyproject_text)
            self.assertIn('attr = "quria.version.VERSION"', pyproject_text)

    def test_cli_version_flag_matches_canonical_version(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            with self.assertRaises(SystemExit) as ctx:
                cli_main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertEqual(buf.getvalue().strip(), f"quria {VERSION}")

    def test_gallery_html_stamps_quria_version_identity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gallery_path = Path(tmp) / "gallery.html"
            render_gallery_html(items=[], gallery_path=gallery_path, embed_images=True)
            content = gallery_path.read_text(encoding="utf-8")
            self.assertIn(f"v{VERSION}", content)
            self.assertIn('meta name="generator"', content)

    def test_bump_version_script_increments_once_and_is_idempotent(self) -> None:
        bump_mod = _load_bump_script()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            ver_file = tmp_dir / "version.py"
            log_file = tmp_dir / "version-bumps.log"
            gh_out = tmp_dir / "github_output.txt"

            ver_file.write_text('"""test"""\nVERSION = "0.1.0"\n', encoding="utf-8")
            log_file.write_text("# header comment\n", encoding="utf-8")

            # First PR bump: 0.1.0 -> 0.1.1
            rc1 = bump_mod.main(
                [
                    "--pr-number",
                    "1",
                    "--merge-sha",
                    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                    "--version-file",
                    str(ver_file),
                    "--log-file",
                    str(log_file),
                    "--github-output",
                    str(gh_out),
                ]
            )
            self.assertEqual(rc1, 0)
            self.assertIn('VERSION = "0.1.1"', ver_file.read_text(encoding="utf-8"))
            log_lines = [
                ln for ln in log_file.read_text(encoding="utf-8").splitlines() if ln and not ln.startswith("#")
            ]
            self.assertEqual(log_lines, ["1 0.1.0 0.1.1 aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"])
            out_text = gh_out.read_text(encoding="utf-8")
            self.assertIn("bumped=true", out_text)
            self.assertIn("old_version=0.1.0", out_text)
            self.assertIn("new_version=0.1.1", out_text)

            # Replay same PR #1: strictly idempotent (no double bump)
            gh_out2 = tmp_dir / "github_output_2.txt"
            rc2 = bump_mod.main(
                [
                    "--pr-number",
                    "1",
                    "--merge-sha",
                    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                    "--version-file",
                    str(ver_file),
                    "--log-file",
                    str(log_file),
                    "--github-output",
                    str(gh_out2),
                ]
            )
            self.assertEqual(rc2, 0)
            self.assertIn('VERSION = "0.1.1"', ver_file.read_text(encoding="utf-8"))
            self.assertIn("bumped=false", gh_out2.read_text(encoding="utf-8"))

            # Next PR #2: 0.1.1 -> 0.1.2
            rc3 = bump_mod.main(
                [
                    "--pr-number",
                    "2",
                    "--merge-sha",
                    "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
                    "--version-file",
                    str(ver_file),
                    "--log-file",
                    str(log_file),
                ]
            )
            self.assertEqual(rc3, 0)
            self.assertIn('VERSION = "0.1.2"', ver_file.read_text(encoding="utf-8"))
            log_lines_after = [
                ln for ln in log_file.read_text(encoding="utf-8").splitlines() if ln and not ln.startswith("#")
            ]
            self.assertEqual(len(log_lines_after), 2)
            self.assertEqual(log_lines_after[1], "2 0.1.1 0.1.2 bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb")

    def test_governance_files_and_optional_workflow_contract(self) -> None:
        self.assertTrue((ROOT / ".github" / "version-bumps.log").is_file())
        self.assertTrue((ROOT / "AGENTS.md").is_file())
        self.assertTrue((ROOT / ".agents" / "rules" / "quria-workflow.md").is_file())
        self.assertTrue((ROOT / "CHANGELOG.md").is_file())

        wf_path = ROOT / ".github" / "workflows" / "version-bump-after-merge.yml"
        if not wf_path.is_file():
            self.skipTest("Add .github/workflows/version-bump-after-merge.yml via GitHub Web UI / local push")
        wf_text = wf_path.read_text(encoding="utf-8")
        self.assertIn("pull_request:", wf_text)
        self.assertIn("types: [closed]", wf_text)
        self.assertIn("github.event.pull_request.merged == true", wf_text)
        # Ensure workflow cannot trigger recursively on bot pushes to main
        self.assertIsNone(re.search(r"(?m)^\s*push:\s*$", wf_text))


if __name__ == "__main__":
    unittest.main()
