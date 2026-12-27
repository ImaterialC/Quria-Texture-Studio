"""Kyouka CLI boundary. No dependency on Kyouka's Python packages."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from .config import QuriaConfig


class CheckError(ValueError):
    """A check could not establish a reliable result."""


def error_message(error: object) -> str:
    if isinstance(error, dict):
        error = error.get("message")
    return " ".join(error.split())[:600] if isinstance(error, str) else ""


class Kyouka:
    def __init__(self, config: QuriaConfig):
        settings = config.kyouka_sync
        root = config.resolve_path(settings.root)
        if root is None or not (root / "kyouka_asset_explorer.py").is_file():
            raise CheckError("Set kyouka_sync.root to the Kyouka installation directory.")
        self.root = root
        self.launcher = [
            settings.python, *settings.python_args, "-B", "-X", "utf8",
            "kyouka_asset_explorer.py",
        ]

    def settings(self) -> dict[str, Any]:
        path = self.root / "kyouka_config.json"
        if not path.is_file():
            path = self.root / "pae_config.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            return {}
        if not isinstance(data, dict):
            raise CheckError("Invalid kyouka_config.json")
        return data

    def version_pin(self) -> int | None:
        data = self.settings()
        value = int(data.get("version") or 0)
        return value if value > 0 else None

    def _request(self, *args: str, timeout: int = 60, sync: bool = False) -> dict[str, Any]:
        try:
            result = subprocess.run(
                [*self.launcher, *args, "--json"], check=False, cwd=self.root, shell=False,
                stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise CheckError(f"Kyouka {args[0]} timed out") from exc
        if result.returncode == 2:
            raise CheckError("Kyouka rejected the command. Check launcher and CLI version.")
        try:
            data = json.loads(result.stdout.decode("utf-8-sig"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise CheckError(f"Invalid Kyouka JSON (exit {result.returncode})") from exc
        if not isinstance(data, dict) or type(data.get("schema_version")) is not int or data["schema_version"] != 1:
            raise CheckError("Unsupported Kyouka response schema")
        if result.returncode == 130 or data.get("status") == "cancelled":
            raise InterruptedError("Kyouka cancelled")
        if sync and result.returncode == 1 and data.get("status") in ("partial", "error"):
            return data
        if result.returncode or data.get("error"):
            message = error_message(data.get("error"))
            raise CheckError(f"Kyouka {args[0]} failed ({data.get('status')}, exit {result.returncode}) {message}")
        return data

    def update_db(self) -> dict[str, Any]:
        return self._request("--update-master-db", timeout=900)

    def extract(self, version: str, selection: Path, output: Path) -> dict[str, Any]:
        return self._request(
            "--version", version, "--manifest", "^unit2_assetmanifest$",
            "--bundle-list", str(selection), "--output", str(output),
            "--mode", "skip", "--convert", "--content-profile", "images",
            timeout=1800, sync=True,
        )

    def check_db(self) -> dict[str, Any]:
        data = self._request("--update-master-db", "--check-only")
        if data.get("status") not in ("up_to_date", "offline_fallback", "update_available"):
            raise CheckError("Unexpected Master DB check status")
        if data.get("provider") != "official_cdb" or data.get("updated") is not False:
            raise CheckError("Expected a read-only official_cdb check")
        return data

    def inventory(self, version: str) -> list[str]:
        data = self._request(
            "--list-bundles", "--version", version, "--manifest", "^unit2_assetmanifest$",
            "--bundle", "^unit_chara_(?:name|serif)_",
        )
        entries = data.get("entries")
        if not (
            data.get("command") == "list_bundles" and data.get("truth_version") == version
            and data.get("status") == "ok" and data.get("complete") is True
            and data.get("manifests_matched") == ["unit2_assetmanifest"]
            and isinstance(entries, list) and type(data.get("count")) is int
            and data["count"] == len(entries)
        ):
            raise CheckError("Incomplete or mismatched JP inventory")
        names = []
        for entry in entries:
            if not (
                isinstance(entry, dict) and entry.get("manifest") == "unit2_assetmanifest"
                and entry.get("kind") == "asset_bundle" and isinstance(entry.get("name"), str)
                and re.fullmatch(r"unit_chara_(?:name|serif)_[^/\\\r\n]+", entry["name"])
            ):
                raise CheckError("Unexpected JP bundle record")
            names.append(entry["name"])
        return names
