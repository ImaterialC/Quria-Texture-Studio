"""Small GitHub Contents client. Public reads never discover local credentials."""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
from urllib import request
from urllib.error import HTTPError
from urllib.parse import quote, urlencode


class GitHubError(RuntimeError):
    """Safe to display. Never propagate request objects, bodies or helper diagnostics."""


def resolve_token() -> str | None:
    for key in ("QURIA_GITHUB_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"):
        if token := os.environ.get(key, "").strip():
            return token
    env = dict(os.environ, GCM_INTERACTIVE="never", GIT_TERMINAL_PROMPT="0",
               GIT_ASKPASS="", SSH_ASKPASS="", GH_PROMPT_DISABLED="1")
    for cmd, data in (
        (["git", "-c", "core.askPass=", "credential", "fill"], "protocol=https\nhost=github.com\n\n"),
        (["gh", "auth", "token", "--hostname", "github.com"], ""),
    ):
        try:
            proc = subprocess.run(cmd, input=data, text=True, encoding="utf-8", capture_output=True,
                                  env=env, shell=False, timeout=10, check=False)
        except (OSError, subprocess.SubprocessError, UnicodeError):
            continue
        if proc.returncode:
            continue
        if cmd[0] == "git":
            token = next((s[9:].strip() for s in proc.stdout.splitlines() if s.startswith("password=")), "")
        else:
            token = proc.stdout.strip()
        if token and not any(c.isspace() for c in token):
            return token
    return None


def _contents(repo: str, path: str, branch: str, *, token: str | None,
              etag: str | None = None, payload: dict | None = None, listing: bool = False):
    url = f"https://api.github.com/repos/{quote(repo)}/contents/{quote(path)}"
    if payload is None:
        url += "?" + urlencode({"ref": branch})
    try:
        req = request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "Quria"})
        if token:
            req.add_unredirected_header("Authorization", f"Bearer {token}")
        if etag:
            req.add_header("If-None-Match", etag)
        if payload is not None:
            req.method = "PUT"
            req.data = json.dumps(payload).encode()
            req.add_header("Content-Type", "application/json")
        with request.urlopen(req, timeout=15) as response:
            return json.load(response), response.headers.get("ETag")
    except HTTPError as exc:
        with exc:
            if listing and exc.code == 304 and etag:
                return None, etag
            if listing and exc.code == 404:
                return [], None
            reason = {
                401: "authentication failed", 403: "access denied or rate limited",
                404: "repository, branch or file unavailable", 409: "file conflict",
                422: "file already exists or request invalid", 429: "rate limited",
            }.get(exc.code, "request failed")
            raise GitHubError(f"GitHub HTTP {exc.code}: {reason}.") from None
    except Exception:
        raise GitHubError("GitHub request failed. Check connectivity and retry.") from None


def _sha(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{40}", value):
        raise GitHubError("GitHub returned an invalid object ID.")
    return value


def list_directory(repo: str, path: str, branch: str, *, etag=None, token=None):
    """Return (entries, ETag). None means unchanged, an empty list means absent or empty."""
    entries, tag = _contents(repo, path, branch, token=token, etag=etag, listing=True)
    if entries is not None:
        if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
            raise GitHubError("Expected a GitHub directory listing.")
        if len(entries) >= 1000:
            raise GitHubError("GitHub directory listing may be truncated. Archive older batches first.")
    return entries, tag


def get_file_text(repo: str, path: str, branch: str, *, token=None) -> tuple[str, str]:
    data, _ = _contents(repo, path, branch, token=token)
    try:
        if data["encoding"] != "base64":
            raise GitHubError("Expected a base64 CSV. Split large GitHub batches into smaller files.")
        raw = base64.b64decode("".join(data["content"].split()), validate=True)
        return raw.decode("utf-8-sig"), _sha(data["sha"])
    except (KeyError, AttributeError, TypeError, ValueError):
        raise GitHubError("Invalid UTF-8 file response from GitHub.") from None


def put_file(repo: str, path: str, branch: str, content: str, message: str, *,
             token: str, sha: str | None = None) -> tuple[str, str, str]:
    if not token:
        raise GitHubError("A GitHub token is required to upload.")
    payload = {"branch": branch, "message": message, "content": base64.b64encode(content.encode()).decode()}
    if sha:
        payload["sha"] = sha
    data, _ = _contents(repo, path, branch, token=token, payload=payload)
    try:
        commit = _sha(data["commit"]["sha"])
        blob = _sha(data["content"]["sha"])
    except (KeyError, TypeError):
        raise GitHubError("Invalid commit response from GitHub.") from None
    return commit, blob, f"https://github.com/{quote(repo)}/blob/{commit}/{quote(path)}"
