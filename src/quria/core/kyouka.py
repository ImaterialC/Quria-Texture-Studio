"""Read-only Kyouka CLI boundary. No dependency on Kyouka's Python packages."""

from __future__ import annotations

import json
import re
import subprocess
from typing import Any

from .config import QuriaConfig


class CheckError(ValueError):
    """A check could not establish a reliable result."""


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

    def version_pin(self) -> int | None:
        path = self.root / "kyouka_config.json"
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise CheckError("Invalid kyouka_config.json")
        value = int(data.get("version") or 0)
        return value if value > 0 else None

    def _request(self, *args: str) -> dict[str, Any]:
        try:
            result = subprocess.run(
                [*self.launcher, *args, "--json"], check=False, cwd=self.root, shell=False,
                stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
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
        if result.returncode or data.get("error"):
            raise CheckError(f"Kyouka {args[0]} failed ({data.get('status')}, exit {result.returncode})")
        return data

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
