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


def normalize_channel_url(raw: str) -> str:
    raw = raw.strip()
    if not raw:
        raise ValueError("Canal não pode ser vazio.")

    if raw.startswith("http://") or raw.startswith("https://"):
        url = raw.rstrip("/")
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
