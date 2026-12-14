"""Protected-folder write barriers and integrity snapshots for Global/ and Manual/."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Iterable, Optional


class ProtectedPathError(PermissionError):
    """Raised when an operation attempts an unauthorized write/overwrite/delete in a protected folder."""


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot_directory_hashes(directory: Path) -> dict[str, str]:
    """Capture relative-path -> SHA-256 snapshot of every file under directory."""
    if not directory.is_dir():
        return {}
    snap: dict[str, str] = {}
    for file_path in sorted(directory.rglob("*")):
        if file_path.is_file():
            rel = file_path.relative_to(directory).as_posix()
            snap[rel] = sha256_file(file_path)
    return snap


class ProtectedFolderGuard:
    """Enforces immutability invariants on Global/ and Manual/ folders.

    Policy:
      - Manual/: strictly read-only across ALL operations (run and promote).
      - Global/: strictly read-only during automated `run`; strictly add-only
        during explicit `promote` (never overwrite or delete existing files).
    """

    def __init__(
        self,
        active_en_dir: Path,
        global_subdir: str = "Global",
        manual_subdir: str = "Manual",
        readonly_fallback_subdirs: Iterable[str] = ("Crunchyroll",),
    ) -> None:
        self.active_en_dir = active_en_dir.resolve()
        self.global_dir = (self.active_en_dir / global_subdir).resolve()
        self.manual_dir = (self.active_en_dir / manual_subdir).resolve()
        seen_names = {global_subdir.casefold(), manual_subdir.casefold()}
        self.readonly_fallback_dirs: tuple[tuple[str, Path], ...] = tuple(
            (sub, (self.active_en_dir / sub).resolve())
            for sub in readonly_fallback_subdirs
            if sub and sub.casefold() not in seen_names
        )

    @staticmethod
    def _is_within(path: Path, parent: Path) -> bool:
        resolved = path.resolve()
        try:
            resolved.relative_to(parent)
            return True
        except ValueError:
            return False

    def is_in_manual(self, target_path: Path) -> bool:
        return self._is_within(target_path, self.manual_dir)

    def is_in_global(self, target_path: Path) -> bool:
        return self._is_within(target_path, self.global_dir)

    def matching_readonly_fallback(self, target_path: Path) -> Optional[tuple[str, Path]]:
        for name, folder in self.readonly_fallback_dirs:
            if self._is_within(target_path, folder):
                return name, folder
        return None

    def assert_run_writable(self, target_path: Path) -> None:
        """During automated `run`, forbid ANY write inside Global/, Crunchyroll/, or Manual/."""
        if self.is_in_manual(target_path):
            raise ProtectedPathError(
                f"Write blocked: '{target_path}' is inside strictly read-only Manual/ ({self.manual_dir})."
            )
        fb = self.matching_readonly_fallback(target_path)
        if fb is not None:
            raise ProtectedPathError(
                f"Write blocked: '{target_path}' is inside strictly read-only legacy {fb[0]}/ ({fb[1]})."
            )
        if self.is_in_global(target_path):
            raise ProtectedPathError(
                f"Write blocked: '{target_path}' is inside protected Global/ ({self.global_dir}). "
                "Automated runs must stage EXACT_MATCH files in work_dir/Staged_Exact_Match/ instead."
            )

    def assert_promote_writable(self, target_path: Path, allow_global_add_only: bool = False) -> None:
        """During explicit `promote`: Manual/ & legacy Crunchyroll/ are forbidden; Global/ is strict add-only."""
        if self.is_in_manual(target_path):
            raise ProtectedPathError(
                f"Promote blocked: '{target_path}' targets strictly read-only Manual/ ({self.manual_dir})."
            )
        fb = self.matching_readonly_fallback(target_path)
        if fb is not None:
            raise ProtectedPathError(
                f"Promote blocked: '{target_path}' targets strictly read-only legacy {fb[0]}/ ({fb[1]})."
            )
        if self.is_in_global(target_path):
            if not allow_global_add_only:
                raise ProtectedPathError(
                    f"Promote blocked: '{target_path}' targets Global/ without explicit add-only authorization."
                )
            if target_path.resolve().exists():
                raise ProtectedPathError(
                    f"Global/ add-only violation: refusing to overwrite existing file '{target_path}'."
                )

    def assert_deletable(self, target_path: Path) -> None:
        """Refuse deleting anything inside Global/, legacy Crunchyroll/, or Manual/."""
        if (
            self.is_in_manual(target_path)
            or self.is_in_global(target_path)
            or self.matching_readonly_fallback(target_path) is not None
        ):
            raise ProtectedPathError(
                f"Delete blocked: '{target_path}' is inside a protected folder (Global/, Crunchyroll/, or Manual/)."
            )

    def capture_protected_snapshots(self) -> dict[str, dict[str, str]]:
        """Take pre-operation SHA-256 snapshots of Global/, Manual/, and legacy read-only folders."""
        snaps: dict[str, dict[str, str]] = {
            "global": snapshot_directory_hashes(self.global_dir),
            "manual": snapshot_directory_hashes(self.manual_dir),
        }
        for name, folder in self.readonly_fallback_dirs:
            snaps[f"readonly::{name}"] = snapshot_directory_hashes(folder)
        return snaps

    def verify_snapshots_unchanged(
        self,
        before: dict[str, dict[str, str]],
        allow_global_additions: bool = False,
    ) -> list[str]:
        """Verify protected folder integrity against a pre-operation snapshot."""
        violations: list[str] = []
        after = self.capture_protected_snapshots()

        # Manual/ must be 100% identical
        manual_before = before.get("manual", {})
        manual_after = after.get("manual", {})
        if manual_before != manual_after:
            added = sorted(set(manual_after) - set(manual_before))
            removed = sorted(set(manual_before) - set(manual_after))
            changed = sorted(
                k for k in (set(manual_before) & set(manual_after)) if manual_before[k] != manual_after[k]
            )
            violations.append(
                f"Manual/ was mutated (added={len(added)}, removed={len(removed)}, modified={len(changed)})."
            )

        # Legacy read-only fallback folders (e.g. Crunchyroll/) must be 100% identical
        for name, _folder in self.readonly_fallback_dirs:
            key = f"readonly::{name}"
            fb_before = before.get(key, {})
            fb_after = after.get(key, {})
            if fb_before != fb_after:
                added = sorted(set(fb_after) - set(fb_before))
                removed = sorted(set(fb_before) - set(fb_after))
                changed = sorted(
                    k for k in (set(fb_before) & set(fb_after)) if fb_before[k] != fb_after[k]
                )
                violations.append(
                    f"Legacy {name}/ was mutated (added={len(added)}, removed={len(removed)}, modified={len(changed)})."
                )

        # Global/: identical unless allow_global_additions=True (still zero removals/modifications)
        global_before = before.get("global", {})
        global_after = after.get("global", {})
        removed_g = sorted(set(global_before) - set(global_after))
        changed_g = sorted(
            k for k in (set(global_before) & set(global_after)) if global_before[k] != global_after[k]
        )
        added_g = sorted(set(global_after) - set(global_before))
        if removed_g or changed_g or (added_g and not allow_global_additions):
            violations.append(
                f"Global/ integrity violation (added={len(added_g)}, removed={len(removed_g)}, modified={len(changed_g)})."
            )

        return violations


def ensure_safe_subdirs(en_root: Path, subdirs: Iterable[str]) -> None:
    """Helper to verify configured provenance subdir names do not escape en_root."""
    root_resolved = en_root.resolve()
    for name in subdirs:
        candidate = (root_resolved / name).resolve()
        try:
            candidate.relative_to(root_resolved)
        except ValueError as err:
            raise ProtectedPathError(f"Provenance subdirectory escapes active_en_dir: {name}") from err
