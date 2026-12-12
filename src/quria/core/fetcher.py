"""Local and HTTP(S) CDN asset/database fetcher with disk caching."""

from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from quria import __version__
from quria.core.config import SourceSpec


@dataclass(frozen=True)
class FetchedResource:
    """Resolved local path for a local or CDN-cached resource."""

    path: Path
    source_kind: str  # "local" or "cdn_cache"
    origin: str
    cache_hit: bool = False


class AssetFetcher:
    """Resolve local paths or fetch & cache CDN URLs into work_dir/cache/."""

    def __init__(self, cache_dir: Path, timeout_seconds: int = 30) -> None:
        self.cache_dir = cache_dir.resolve()
        self.timeout_seconds = timeout_seconds
        self.index_path = self.cache_dir / "cache_index.json"

    def _load_index(self) -> dict[str, dict[str, str]]:
        if not self.index_path.is_file():
            return {}
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_index(self, index: dict[str, dict[str, str]]) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.index_path.write_text(
            json.dumps(index, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    @staticmethod
    def _url_cache_key(url: str) -> str:
        return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]

    def _download_file(self, url: str, default_name: str, force_refresh: bool = False) -> FetchedResource:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        index = self._load_index()
        key = self._url_cache_key(url)
        parsed = urllib.parse.urlparse(url)
        raw_name = Path(urllib.parse.unquote(parsed.path)).name or default_name
        is_gzip = raw_name.casefold().endswith(".gz")
        target_name = raw_name[:-3] if is_gzip else raw_name
        cached_path = self.cache_dir / f"{key}_{target_name}"
        meta = index.get(key, {})

        headers = {"User-Agent": f"Quria-Texture-Studio/{__version__}"}
        if not force_refresh and cached_path.is_file():
            if meta.get("etag"):
                headers["If-None-Match"] = meta["etag"]
            if meta.get("last_modified"):
                headers["If-Modified-Since"] = meta["last_modified"]

        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                tmp_path = cached_path.with_suffix(cached_path.suffix + ".tmp")
                with tmp_path.open("wb") as out_stream:
                    if is_gzip:
                        with gzip.GzipFile(fileobj=resp) as gz_stream:
                            shutil.copyfileobj(gz_stream, out_stream)
                    else:
                        shutil.copyfileobj(resp, out_stream)
                tmp_path.replace(cached_path)
                index[key] = {
                    "url": url,
                    "path": str(cached_path),
                    "etag": resp.headers.get("ETag", "") or "",
                    "last_modified": resp.headers.get("Last-Modified", "") or "",
                }
                self._save_index(index)
                return FetchedResource(
                    path=cached_path,
                    source_kind="cdn_cache",
                    origin=url,
                    cache_hit=False,
                )
        except urllib.error.HTTPError as err:
            if err.code == 304 and cached_path.is_file():
                return FetchedResource(
                    path=cached_path,
                    source_kind="cdn_cache",
                    origin=url,
                    cache_hit=True,
                )
            if cached_path.is_file() and not force_refresh:
                return FetchedResource(
                    path=cached_path,
                    source_kind="cdn_cache",
                    origin=url,
                    cache_hit=True,
                )
            raise RuntimeError(f"Failed to fetch CDN resource {url}: HTTP {err.code}") from err
        except Exception as err:
            if cached_path.is_file() and not force_refresh:
                return FetchedResource(
                    path=cached_path,
                    source_kind="cdn_cache",
                    origin=url,
                    cache_hit=True,
                )
            raise RuntimeError(f"Failed to fetch CDN resource {url}: {err}") from err

    def resolve_file(
        self,
        spec: SourceSpec,
        base_dir: Path,
        default_name: str,
        required: bool = True,
        allow_network: bool = True,
        force_refresh: bool = False,
    ) -> Optional[FetchedResource]:
        """Resolve a single file from local_path or cdn_url according to spec.prefer."""
        prefer = spec.normalized_prefer()
        local = spec.resolved_local_path(base_dir)
        cdn = (spec.cdn_url or "").strip()

        def try_local() -> Optional[FetchedResource]:
            if local is not None and local.is_file():
                return FetchedResource(path=local, source_kind="local", origin=str(local), cache_hit=True)
            return None

        def try_cdn() -> Optional[FetchedResource]:
            if cdn and allow_network:
                return self._download_file(cdn, default_name=default_name, force_refresh=force_refresh)
            return None

        order = [try_local] if prefer == "local_only" else (
            [try_cdn] if prefer == "cdn_only" else (
                [try_cdn, try_local] if prefer == "cdn_then_local" else [try_local, try_cdn]
            )
        )

        last_error: Optional[Exception] = None
        for step in order:
            try:
                res = step()
                if res is not None:
                    return res
            except Exception as err:
                last_error = err

        if required:
            if last_error is not None:
                raise last_error
            raise FileNotFoundError(
                f"Required file '{default_name}' not found (local={local!s}, cdn={cdn!r})."
            )
        return None

    def resolve_directory(
        self,
        spec: SourceSpec,
        base_dir: Path,
        default_name: str,
        required: bool = True,
        allow_network: bool = True,
        force_refresh: bool = False,
    ) -> Optional[FetchedResource]:
        """Resolve a local directory or a CDN .zip archive unpacked into cache/."""
        prefer = spec.normalized_prefer()
        local = spec.resolved_local_path(base_dir)
        cdn = (spec.cdn_url or "").strip()

        def try_local() -> Optional[FetchedResource]:
            if local is not None and local.is_dir():
                return FetchedResource(path=local, source_kind="local", origin=str(local), cache_hit=True)
            return None

        def try_cdn_zip() -> Optional[FetchedResource]:
            if not (cdn and allow_network):
                return None
            fetched = self._download_file(cdn, default_name=f"{default_name}.zip", force_refresh=force_refresh)
            unpack_dir = self.cache_dir / f"{self._url_cache_key(cdn)}_{default_name}_unpacked"
            if force_refresh or not unpack_dir.is_dir() or not fetched.cache_hit:
                if unpack_dir.exists():
                    shutil.rmtree(unpack_dir)
                unpack_dir.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(fetched.path, "r") as zf:
                    zf.extractall(unpack_dir)
            return FetchedResource(
                path=unpack_dir,
                source_kind="cdn_cache",
                origin=cdn,
                cache_hit=fetched.cache_hit,
            )

        order = [try_local] if prefer == "local_only" else (
            [try_cdn_zip] if prefer == "cdn_only" else (
                [try_cdn_zip, try_local] if prefer == "cdn_then_local" else [try_local, try_cdn_zip]
            )
        )

        last_error: Optional[Exception] = None
        for step in order:
            try:
                res = step()
                if res is not None:
                    return res
            except Exception as err:
                last_error = err

        if required:
            if last_error is not None:
                raise last_error
            raise FileNotFoundError(
                f"Required directory '{default_name}' not found (local={local!s}, cdn={cdn!r})."
            )
        return None
