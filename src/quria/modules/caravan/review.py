"""The current review inventory is the only source of promotable drafts."""

from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote

from quria import APP_BRANDING, __version__
from quria.core.plugin import TriageDecision

from .sources import Inputs, JP


def save_work(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = NamedTemporaryFile(dir=path.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(data)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def save_inventory(paths: Inputs, decisions: list[TriageDecision]) -> Path:
    report = paths.reports / "coverage.json"
    rows = [{
        "filename": d.filename, "id": d.texture_id, "status": d.mapping_status,
        "jp": d.unit_name_jp, "text": d.target_text_en, "source": d.name_source,
        "reason": d.reason, "jp_sha256": d.jp_sha256, "draft_sha256": d.source_sha256,
        "manual": str(d.source_en_path or ""), "installed": str(d.active_en_path or ""),
    } for d in decisions]
    data = {"jp": str(paths.jp), "output": str(paths.output), "rows": rows}
    save_work(report, json.dumps(data, ensure_ascii=False, indent=2).encode())
    return report


def inventory(paths: Inputs) -> list[dict]:
    data = json.loads((paths.reports / "coverage.json").read_text(encoding="utf8"))
    if data["jp"] != str(paths.jp) or data["output"] != str(paths.output):
        raise ValueError("Caravan roots changed. Run Pipeline again.")
    seen = set()
    for row in data["rows"]:
        match = JP.fullmatch(row["filename"])
        if not match or int(match[1]) != row["id"] or row["id"] in seen:
            raise ValueError("Invalid Caravan inventory. Run Pipeline again.")
        seen.add(row["id"])
    return data["rows"]


def reviewed_bytes(paths: Inputs, row: dict) -> bytes:
    draft = paths.drafts / row["filename"]
    if draft.resolve() != draft or row["status"] != "DRAFT":
        raise ValueError(f"Invalid draft: {draft}")
    data = draft.read_bytes()
    jp = paths.jp / row["filename"]
    if sha256(data).hexdigest() != row["draft_sha256"] or sha256(jp.read_bytes()).hexdigest() != row["jp_sha256"]:
        raise ValueError(f"JP or draft changed for {draft.name}. Run Pipeline again.")
    return data


def gallery(paths: Inputs, embed: bool, output: Path | None = None) -> dict:
    target = (output or paths.reports / "gallery.html").resolve()
    if not target.is_relative_to(paths.work) or target.suffix.lower() != ".html":
        raise ValueError(f"Keep Caravan HTML inside {paths.work}")

    def image(path: Path, label: str) -> str:
        if embed:
            src = "data:image/png;base64," + b64encode(path.read_bytes()).decode("ascii")
        else:
            try:
                src = quote(Path(os.path.relpath(path, target.parent)).as_posix())
            except ValueError:  # Different Windows volumes
                src = path.as_uri()
        return f'<img alt="{label}" src="{escape(src)}" width="512" height="128">'

    parts = [
        '<!doctype html><meta charset="utf-8"><title>Quria · Caravan</title>',
        f'<meta name="generator" content="{escape(APP_BRANDING)} v{escape(__version__)}">',
        '<style>body{background:#151924;color:#eee;font:16px system-ui;margin:2em}'
        'article{border-top:1px solid #566;padding:1em 0}img{background:repeating-conic-gradient('
        '#323949 0 25%,#454e61 0 50%) 0/24px 24px}div{display:flex;gap:12px}h2{color:#ffdc75}</style>',
        '<h1>Caravan · JP / English</h1>',
    ]
    rows = inventory(paths)
    for row in sorted(rows, key=lambda r: r["status"] != "DRAFT"):
        parts.append(f'<article><b>{row["id"]:06d} · {escape(row["status"])}</b>')
        if row["status"] == "DRAFT":
            reviewed_bytes(paths, row)
            parts.extend([f'<h2>{escape(row["text"])}</h2><div>',
                          image(paths.jp / row["filename"], "JP"),
                          image(paths.drafts / row["filename"], "English"), "</div>"])
        parts.append(f'<p>{escape(row["reason"])}</p></article>')
    save_work(target, "\n".join(parts).encode())
    return {"gallery": target, "embed_images": embed, "jp_ref_copied": 0}
