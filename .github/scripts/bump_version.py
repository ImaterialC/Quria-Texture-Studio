#!/usr/bin/env python3
"""Increment Quria's canonical patch version (x.y.z -> x.y.(z+1)) once per merged PR.

Used by `.github/workflows/version-bump-after-merge.yml` and verified by offline
unit tests in `tests/test_versioning_and_governance.py`.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from quria.version import bump_patch, validate_version  # noqa: E402

_ASSIGNMENT_RE = re.compile(r'^VERSION = "([^"]+)"$', re.MULTILINE)


def pr_already_recorded(log_path: Path, pr_number: int) -> bool:
    """Return True if `pr_number` already has a recorded entry in the audit log."""
    if not log_path.is_file():
        return False
    target = str(pr_number)
    for raw_line in log_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.split()[0] == target:
            return True
    return False


def read_version_from_file(version_path: Path) -> str:
    """Extract and validate the single canonical `VERSION = "..."` assignment."""
    source = version_path.read_text(encoding="utf-8")
    matches = _ASSIGNMENT_RE.findall(source)
    if len(matches) != 1:
        raise RuntimeError(
            f"Expected exactly one canonical VERSION assignment in {version_path}, found {len(matches)}."
        )
    return validate_version(matches[0])


def apply_patch_bump(
    *,
    pr_number: int,
    merge_sha: str,
    version_path: Path,
    log_path: Path,
    dry_run: bool = False,
) -> dict[str, str | bool]:
    """Bump patch version in `version_path` and append an audit entry to `log_path`."""
    if pr_number <= 0:
        raise ValueError(f"PR number must be a positive integer, got {pr_number}.")
    clean_sha = merge_sha.strip()
    if not clean_sha:
        raise ValueError("merge_sha must be non-empty.")

    if pr_already_recorded(log_path, pr_number):
        current = read_version_from_file(version_path)
        return {
            "bumped": False,
            "old_version": current,
            "new_version": current,
            "reason": f"PR #{pr_number} already recorded in {log_path}",
        }

    old_version = read_version_from_file(version_path)
    new_version = bump_patch(old_version)
    source = version_path.read_text(encoding="utf-8")
    updated, count = _ASSIGNMENT_RE.subn(f'VERSION = "{new_version}"', source, count=1)
    if count != 1:
        raise RuntimeError(f"Failed to replace canonical VERSION assignment in {version_path}.")

    entry = f"{pr_number} {old_version} {new_version} {clean_sha}\n"
    if not dry_run:
        version_path.write_text(updated, encoding="utf-8", newline="\n")
        log_path.parent.mkdir(parents=True, exist_ok=True)
        existing = log_path.read_text(encoding="utf-8") if log_path.is_file() else ""
        if existing and not existing.endswith("\n"):
            existing += "\n"
        log_path.write_text(existing + entry, encoding="utf-8", newline="\n")

    return {
        "bumped": True,
        "old_version": old_version,
        "new_version": new_version,
        "reason": f"PR #{pr_number} advanced version {old_version} -> {new_version}",
    }


def _write_github_output(output_path: Path, result: dict[str, str | bool]) -> None:
    lines = [
        f"bumped={'true' if result['bumped'] else 'false'}",
        f"old_version={result['old_version']}",
        f"new_version={result['new_version']}",
    ]
    with output_path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Increment Quria patch version once per merged PR.")
    parser.add_argument("--pr-number", type=int, required=True, help="Merged pull request number.")
    parser.add_argument("--merge-sha", type=str, required=True, help="Merge commit SHA on main.")
    parser.add_argument(
        "--version-file",
        type=Path,
        default=ROOT / "src" / "quria" / "version.py",
        help="Path to canonical version.py.",
    )
    parser.add_argument(
        "--log-file",
        type=Path,
        default=ROOT / ".github" / "version-bumps.log",
        help="Path to version bump audit ledger.",
    )
    parser.add_argument("--github-output", type=Path, default=None, help="Optional $GITHUB_OUTPUT file path.")
    parser.add_argument("--dry-run", action="store_true", help="Compute bump without writing files.")
    args = parser.parse_args(argv)

    result = apply_patch_bump(
        pr_number=args.pr_number,
        merge_sha=args.merge_sha,
        version_path=args.version_file,
        log_path=args.log_file,
        dry_run=args.dry_run,
    )
    if args.github_output is not None:
        _write_github_output(args.github_output, result)
    print(result["reason"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
