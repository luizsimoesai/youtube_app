import time
from datetime import datetime
from typing import Callable, Optional
from urllib.parse import parse_qs, urlparse

import yt_dlp

YOUTUBE_TAB_SUFFIXES = (
    "/videos",
    "/streams",
    "/shorts",
    "/playlists",
    "/community",
    "/about",
    "/featured",
)

ALLOWED_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "www.youtu.be",
}


def _is_url(raw: str) -> bool:
    return raw.startswith("http://") or raw.startswith("https://")


def _parse_youtube_url(url: str):
    parsed = urlparse(url)
    hostname = (parsed.hostname or "").lower()
    if hostname not in ALLOWED_YOUTUBE_HOSTS:
        raise ValueError("Canal deve ser uma URL do YouTube.")
    return parsed


def classify_source(raw: str) -> tuple[str, str]:
    raw = raw.strip()
    if not raw:
        raise ValueError("Entrada não pode ser vazia.")
    if not _is_url(raw):
        return "channel", normalize_channel_url(raw)

    parsed = _parse_youtube_url(raw)
    hostname = (parsed.hostname or "").lower()
    path = parsed.path.rstrip("/")
    query = parse_qs(parsed.query)
    if hostname in {"youtu.be", "www.youtu.be"} and path:
        return "video", raw
    if path == "/watch" and query.get("v"):
        return "video", raw
    if path.startswith("/shorts/"):
        return "video", raw
    if path == "/playlist" and query.get("list"):
        return "playlist", raw
    return "channel", normalize_channel_url(raw)


def normalize_channel_url(raw: str) -> str:
    raw = raw.strip()
    if not raw:
        raise ValueError("Canal não pode ser vazio.")

    if _is_url(raw):
        url = raw.rstrip("/")
        _parse_youtube_url(url)
        for suffix in YOUTUBE_TAB_SUFFIXES:
            if url.endswith(suffix):
                url = url[: -len(suffix)]
                break
        return f"{url}/videos"

    handle = raw if raw.startswith("@") else f"@{raw}"
    return f"https://www.youtube.com/{handle}/videos"


class ChannelNotFoundError(Exception):
    pass


def get_channel_video_ids(channel_url: str) -> list[str]:
    ydl_opts = {
        "extract_flat": "in_playlist",
        "quiet": True,
        "skip_download": True,
        "ignoreerrors": True,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(channel_url, download=False)
    except yt_dlp.utils.DownloadError as exc:
        raise ChannelNotFoundError(
            f"Não foi possível acessar o canal: {exc}"
        ) from exc

    if not info:
        raise ChannelNotFoundError("Canal não encontrado ou sem vídeos.")

    video_ids: list[str] = []
    for entry in info.get("entries") or []:
        if not entry:
            continue
        if entry.get("_type") == "playlist" and "entries" in entry:
            for sub in entry["entries"] or []:
                if sub and "id" in sub:
                    video_ids.append(sub["id"])
        elif "id" in entry:
            video_ids.append(entry["id"])

    if not video_ids:
        raise ChannelNotFoundError("Canal não encontrado ou sem vídeos publicados.")

    return video_ids


def _get_video_details_once(video_id: str) -> Optional[dict]:
    url = f"https://www.youtube.com/watch?v={video_id}"
    ydl_opts = {
        "quiet": True,
        "skip_download": True,
        "ignoreerrors": True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)

    if not info or not info.get("upload_date"):
        return None

    return {
        "id": video_id,
        "title": info.get("title") or "",
        "description": info.get("description") or "",
        "upload_date": info["upload_date"],
        "url": url,
    }


def get_video_details(
    video_id: str, retries: int = 1, backoff_seconds: float = 2.0
) -> Optional[dict]:
    attempts = retries + 1
    for attempt in range(attempts):
        try:
            return _get_video_details_once(video_id)
        except Exception:
            if attempt < attempts - 1:
                time.sleep(backoff_seconds)
    return None


def _parse_date_boundary(date_str: Optional[str]) -> Optional[datetime]:
    if not date_str:
        return None
    return datetime.strptime(date_str, "%Y-%m-%d")


def extract_channel(
    channel_url: str,
    start_date: Optional[str],
    end_date: Optional[str],
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> list[dict]:
    start_dt = _parse_date_boundary(start_date)
    end_dt = _parse_date_boundary(end_date)

    video_ids = get_channel_video_ids(channel_url)
    total = len(video_ids)
    results: list[dict] = []

    for index, video_id in enumerate(video_ids, start=1):
        details = get_video_details(video_id)
        if on_progress:
            on_progress(index, total)

        if not details:
            continue

        video_dt = datetime.strptime(details["upload_date"], "%Y%m%d")

        if start_dt and video_dt < start_dt:
            # A listagem do canal é cronológica decrescente: a partir daqui
            # todos os vídeos restantes são ainda mais antigos.
            break

        if end_dt and video_dt > end_dt:
            continue

        results.append(details)

    return results
