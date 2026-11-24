import json
import os
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Optional

from app.exports import build_csv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FALLBACK_SLUG = "untitled"


def slugify(text: str, max_len: int = 60) -> str:
    normalized = unicodedata.normalize("NFKD", str(text or ""))
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")[:max_len].strip("-")
    return slug or FALLBACK_SLUG


def _safe_id(video_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "", str(video_id or "")) or "no-id"


def _format_date(upload_date: str) -> str:
    value = str(upload_date or "")
    if re.fullmatch(r"\d{8}", value):
        return f"{value[:4]}-{value[4:6]}-{value[6:]}"
    return "no-date"


def get_outputs_root() -> Path:
    configured = os.environ.get("OUTPUTS_DIR")
    return Path(configured) if configured else PROJECT_ROOT / "outputs"


def _create_unique_folder(root: Path, base_name: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    counter = 1
    while True:
        name = base_name if counter == 1 else f"{base_name}-{counter}"
        try:
            (root / name).mkdir()
            return root / name
        except FileExistsError:
            counter += 1


def _video_markdown(video: dict) -> str:
    title = video.get("title") or "Untitled"
    if video.get("transcript_status") == "ok" and video.get("transcript"):
        transcript = video["transcript"]
    else:
        transcript = "_(no transcript available)_"
    language = video.get("transcript_language") or "unknown"
    return (
        f"# {title}\n\n"
        f"- Date: {_format_date(video.get('upload_date'))}\n"
        f"- URL: {video.get('url', '')}\n"
        f"- Transcript language: {language}\n\n"
        f"## Description\n\n{video.get('description') or ''}\n\n"
        f"## Transcript\n\n{transcript}\n"
    )


def write_output_folder(
    root: Path,
    source_title: str,
    videos: list[dict],
    today: date,
    skipped: Optional[list[dict]] = None,
) -> Path:
    folder = _create_unique_folder(Path(root), f"{slugify(source_title)}_{today.isoformat()}")
    index_lines = [f"# {source_title}", "", f"Generated on {today.isoformat()} - {len(videos)} video(s).", ""]
    used: set[str] = set()
    for video in videos:
        base = f"{_format_date(video.get('upload_date'))}_{slugify(video.get('title'))}_{_safe_id(video.get('id'))}"
        filename, n = f"{base}.md", 2
        while filename.lower() in used:
            filename, n = f"{base}-{n}.md", n + 1
        used.add(filename.lower())
        (folder / filename).write_text(_video_markdown(video), encoding="utf-8")
        index_lines.append(f"- [{video.get('title') or 'Untitled'}]({filename})")
    if skipped:
        index_lines += ["", "## Skipped videos", "", "No metadata available (private, removed or unavailable):", ""]
        index_lines += [f"- {item['url']}" for item in skipped]
    (folder / "index.md").write_text("\n".join(index_lines) + "\n", encoding="utf-8")
    (folder / "videos.json").write_text(json.dumps(videos, ensure_ascii=False, indent=2), encoding="utf-8")
    (folder / "videos.csv").write_text(build_csv(videos, True), encoding="utf-8", newline="")
    return folder
