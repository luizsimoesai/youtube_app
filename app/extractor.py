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
