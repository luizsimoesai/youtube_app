import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional
from urllib.parse import parse_qs, urlparse

import yt_dlp

# Base yt-dlp options shared by every extraction call.
# YouTube requires a JavaScript runtime to solve its challenges; yt-dlp only
# enables deno by default, so we explicitly enable Node.js.
BASE_YDL_OPTS = {
    "quiet": True,
    "skip_download": True,
    "ignoreerrors": True,
    "js_runtimes": {"node": {}},
}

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
        raise ValueError("Channel must be a YouTube URL.")
    return parsed


def classify_source(raw: str) -> tuple[str, str]:
    raw = raw.strip()
    if not raw:
        raise ValueError("Input cannot be empty.")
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
        raise ValueError("Channel cannot be empty.")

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


def _extract_video_id(url: str) -> str:
    parsed = _parse_youtube_url(url)
    hostname = (parsed.hostname or "").lower()
    path = parsed.path.rstrip("/")
    video_id = ""
    if hostname in {"youtu.be", "www.youtu.be"}:
        video_id = path.lstrip("/").split("/")[0]
    elif path == "/watch":
        video_id = (parse_qs(parsed.query).get("v") or [""])[0]
    elif path.startswith("/shorts/"):
        video_id = path[len("/shorts/"):].split("/")[0]
    if not video_id:
        raise ValueError("Invalid video URL.")
    return video_id


def _flatten_entries(info: dict) -> list[str]:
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
    return video_ids


def list_source_videos(url: str, kind: str) -> tuple[str, list[str]]:
    if kind == "video":
        video_id = _extract_video_id(url)
        watch_url = f"https://www.youtube.com/watch?v={video_id}"
        ydl_opts = dict(BASE_YDL_OPTS)
    else:
        watch_url = url
        ydl_opts = {**BASE_YDL_OPTS, "extract_flat": "in_playlist"}
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(watch_url, download=False)
    except yt_dlp.utils.DownloadError as exc:
        raise ChannelNotFoundError(f"Could not access the source: {exc}") from exc

    if not info:
        raise ChannelNotFoundError("Source not found or has no videos.")

    if kind == "video":
        return info.get("title") or video_id, [video_id]

    video_ids = _flatten_entries(info)
    if not video_ids:
        raise ChannelNotFoundError("Source not found or has no published videos.")

    if kind == "playlist":
        title = info.get("title")
    else:
        title = info.get("channel") or info.get("uploader") or info.get("title")
    return title or "", video_ids


def get_channel_video_ids(channel_url: str) -> list[str]:
    return list_source_videos(channel_url, "channel")[1]


def _json3_url(entries) -> Optional[str]:
    # Tracks with `tlang=` are automatic translations, never the original language.
    for entry in entries or []:
        if not isinstance(entry, dict) or entry.get("ext") != "json3":
            continue
        url = entry.get("url")
        if url and "tlang=" not in url:
            return url
    return None


def _original_language(info: dict) -> Optional[str]:
    """Language originally spoken in the video.

    For videos with automatic dubbing, `info["language"]` describes the
    chosen format (which may be a dub), and there are `*-orig` keys for every
    dubbed language. The reliable signal is the audio track marked "original".
    """
    for fmt in info.get("formats") or []:
        note = (fmt.get("format_note") or "").lower()
        if fmt.get("language") and "original" in note and fmt.get("acodec") != "none":
            return fmt["language"]
    if info.get("language"):
        return info["language"]
    for key in info.get("automatic_captions") or {}:
        if key.endswith("-orig"):
            return key[: -len("-orig")]
    return None


def pick_subtitle_track(info: dict) -> Optional[tuple[str, str]]:
    lang = _original_language(info)
    if not lang:
        return None
    base = lang.split("-")[0]

    manual = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}

    candidates = [manual.get(lang), manual.get(base)]
    candidates += [
        entries for key, entries in manual.items()
        if key not in (lang, base) and key.startswith(f"{base}-")
    ]
    candidates += [
        auto.get(f"{lang}-orig"), auto.get(f"{base}-orig"), auto.get(base)
    ]
    for entries in candidates:
        url = _json3_url(entries)
        if url:
            return base, url
    return None


def json3_to_text(data: dict) -> str:
    events = data.get("events") or []
    text = " ".join(
        "".join(seg.get("utf8") or "" for seg in event.get("segs") or [])
        for event in events
    )
    return " ".join(text.split())


def fetch_transcript(ydl, info: dict) -> tuple[Optional[str], Optional[str]]:
    try:
        track = pick_subtitle_track(info)
        if not track:
            return None, None
        lang, url = track
        body = ydl.urlopen(url).read()
        text = json3_to_text(json.loads(body))
        if not text:
            return None, None
        return text, lang
    except Exception:
        logging.getLogger(__name__).debug(
            "Failed to fetch/read subtitles", exc_info=True
        )
        return None, None


def _get_video_details_once(
    video_id: str,
    include_transcript: bool = False,
    keep: Optional[Callable[[str], bool]] = None,
) -> Optional[dict]:
    url = f"https://www.youtube.com/watch?v={video_id}"
    ydl_opts = dict(BASE_YDL_OPTS)
    if include_transcript:
        ydl_opts["writesubtitles"] = True
        ydl_opts["writeautomaticsub"] = True
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        if not info or not info.get("upload_date"):
            return None
        # Outside the period: do not download subtitles (extract_source will discard the video).
        wants_transcript = include_transcript and (
            keep is None or keep(info["upload_date"])
        )
        transcript, language = (
            fetch_transcript(ydl, info) if wants_transcript else (None, None)
        )

    details = {
        "id": video_id,
        "title": info.get("title") or "",
        "description": info.get("description") or "",
        "upload_date": info["upload_date"],
        "url": url,
    }
    if wants_transcript:
        details["transcript"] = transcript
        details["transcript_language"] = language
        details["transcript_status"] = "ok" if transcript else "unavailable"
    return details


def get_video_details(
    video_id: str,
    retries: int = 1,
    backoff_seconds: float = 2.0,
    include_transcript: bool = False,
    keep: Optional[Callable[[str], bool]] = None,
) -> Optional[dict]:
    attempts = retries + 1
    for attempt in range(attempts):
        try:
            return _get_video_details_once(video_id, include_transcript, keep)
        except Exception:
            if attempt < attempts - 1:
                time.sleep(backoff_seconds)
    return None


def _parse_date_boundary(date_str: Optional[str]) -> Optional[datetime]:
    if not date_str:
        return None
    return datetime.strptime(date_str, "%Y-%m-%d")


@dataclass
class ExtractionResult:
    source_title: str
    videos: list[dict]
    # Videos in the listing without metadata (private, removed, unavailable).
    skipped: list[dict] = field(default_factory=list)


def extract_source(
    url: str,
    kind: str,
    start_date: Optional[str],
    end_date: Optional[str],
    include_transcript: bool,
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> ExtractionResult:
    use_dates = kind != "video"
    start_dt = _parse_date_boundary(start_date) if use_dates else None
    end_dt = _parse_date_boundary(end_date) if use_dates else None

    title, video_ids = list_source_videos(url, kind)
    total = len(video_ids)
    results: list[dict] = []
    skipped: list[dict] = []

    def in_range(upload_date: str) -> bool:
        video_dt = datetime.strptime(upload_date, "%Y%m%d")
        if start_dt and video_dt < start_dt:
            return False
        if end_dt and video_dt > end_dt:
            return False
        return True

    for index, video_id in enumerate(video_ids, start=1):
        details = get_video_details(
            video_id, include_transcript=include_transcript, keep=in_range
        )
        if on_progress:
            on_progress(index, total)

        if not details:
            skipped.append(
                {"id": video_id, "url": f"https://www.youtube.com/watch?v={video_id}"}
            )
            continue

        video_dt = datetime.strptime(details["upload_date"], "%Y%m%d")

        if start_dt and video_dt < start_dt:
            if kind == "channel":
                # The channel listing is in reverse chronological order: from here on
                # all remaining videos are even older.
                break
            continue

        if end_dt and video_dt > end_dt:
            continue

        results.append(details)

    return ExtractionResult(source_title=title, videos=results, skipped=skipped)
