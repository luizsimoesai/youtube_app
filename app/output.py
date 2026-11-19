import json
import os
import re
import unicodedata
from datetime import date
from pathlib import Path

from app.exports import build_csv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FALLBACK_SLUG = "sem-titulo"


def slugify(text: str, max_len: int = 60) -> str:
    normalized = unicodedata.normalize("NFKD", str(text or ""))
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")[:max_len].strip("-")
    return slug or FALLBACK_SLUG


def _safe_id(video_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "", str(video_id or "")) or "sem-id"


def _format_date(upload_date: str) -> str:
    value = str(upload_date or "")
    if re.fullmatch(r"\d{8}", value):
        return f"{value[:4]}-{value[4:6]}-{value[6:]}"
    return "sem-data"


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
    title = video.get("title") or "Sem título"
    if video.get("transcript_status") == "ok" and video.get("transcript"):
        transcript = video["transcript"]
    else:
        transcript = "_(sem transcrição disponível)_"
    language = video.get("transcript_language") or "desconhecido"
    return (
        f"# {title}\n\n"
        f"- Data: {_format_date(video.get('upload_date'))}\n"
        f"- URL: {video.get('url', '')}\n"
        f"- Idioma da transcrição: {language}\n\n"
        f"## Descrição\n\n{video.get('description') or ''}\n\n"
        f"## Transcrição\n\n{transcript}\n"
    )


def write_output_folder(root: Path, source_title: str, videos: list[dict], today: date) -> Path:
    folder = _create_unique_folder(Path(root), f"{slugify(source_title)}_{today.isoformat()}")
    index_lines = [f"# {source_title}", "", f"Gerado em {today.isoformat()} - {len(videos)} vídeo(s).", ""]
    used: set[str] = set()
    for video in videos:
        base = f"{_format_date(video.get('upload_date'))}_{slugify(video.get('title'))}_{_safe_id(video.get('id'))}"
        filename, n = f"{base}.md", 2
        while filename.lower() in used:
            filename, n = f"{base}-{n}.md", n + 1
        used.add(filename.lower())
        (folder / filename).write_text(_video_markdown(video), encoding="utf-8")
        index_lines.append(f"- [{video.get('title') or 'Sem título'}]({filename})")
    (folder / "index.md").write_text("\n".join(index_lines) + "\n", encoding="utf-8")
    (folder / "videos.json").write_text(json.dumps(videos, ensure_ascii=False, indent=2), encoding="utf-8")
    (folder / "videos.csv").write_text(build_csv(videos, True), encoding="utf-8", newline="")
    return folder
