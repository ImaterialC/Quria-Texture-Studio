"""Canonical semantic version (x.y.z) for Quria: PriconneRe:TL Texture Studio.

Single source of truth imported by `quria.__init__` and `pyproject.toml`.
Patch versions (`z+1`) are incremented automatically after each merged PR to `main`
by `.github/workflows/version-bump-after-merge.yml`.
"""

from __future__ import annotations

import re

VERSION = "0.1.11"
_VERSION_PATTERN = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


def parse_version(version: str) -> tuple[int, int, int]:
    """Validate and parse a strict `x.y.z` semantic version string."""
    if not isinstance(version, str):
        raise ValueError(f"Version must be a string, got {type(version).__name__}.")
    match = _VERSION_PATTERN.fullmatch(version.strip())
    if match is None:
        raise ValueError(
            f"Invalid semantic version {version!r}; expected strict 'x.y.z' (no leading zeros or suffixes)."
        )
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def validate_version(version: str) -> str:
    """Return normalized `x.y.z` version string or raise ValueError."""
    major, minor, patch = parse_version(version)
    return f"{major}.{minor}.{patch}"


def bump_patch(version: str) -> str:
    """Return the next patch version (`x.y.(z+1)`)."""
    major, minor, patch = parse_version(version)
    return f"{major}.{minor}.{patch + 1}"


__all__ = [
    "VERSION",
    "parse_version",
    "validate_version",
    "bump_patch",
]
