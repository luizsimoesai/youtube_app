import pytest

from app.extractor import classify_source, normalize_channel_url


def test_normalize_full_url_with_videos_suffix_unchanged():
    assert (
        normalize_channel_url("https://www.youtube.com/@nome/videos")
        == "https://www.youtube.com/@nome/videos"
    )


def test_normalize_full_url_without_suffix_appends_videos():
    assert (
        normalize_channel_url("https://www.youtube.com/@nome")
        == "https://www.youtube.com/@nome/videos"
    )


def test_normalize_full_url_with_other_tab_replaces_with_videos():
    assert (
        normalize_channel_url("https://www.youtube.com/@nome/streams")
        == "https://www.youtube.com/@nome/videos"
    )


def test_normalize_handle_with_at_builds_url():
    assert normalize_channel_url("@nome") == "https://www.youtube.com/@nome/videos"


def test_normalize_bare_name_builds_url():
    assert normalize_channel_url("nome") == "https://www.youtube.com/@nome/videos"


def test_normalize_blank_raises_value_error():
    with pytest.raises(ValueError):
        normalize_channel_url("   ")


def test_normalize_rejects_non_youtube_host_ip():
    with pytest.raises(ValueError):
        normalize_channel_url("https://169.254.169.254/videos")


def test_normalize_rejects_non_youtube_host_lookalike_domain():
    with pytest.raises(ValueError):
        normalize_channel_url("https://evil.example.com/@x/videos")


from unittest.mock import MagicMock, patch

from app.extractor import ChannelNotFoundError, get_channel_video_ids


def _make_fake_ydl(extract_info_return):
    fake_ydl = MagicMock()
    fake_ydl.__enter__.return_value = fake_ydl
    fake_ydl.__exit__.return_value = False
    fake_ydl.extract_info.return_value = extract_info_return
    return fake_ydl


@patch("app.extractor.yt_dlp.YoutubeDL")
def test_get_channel_video_ids_flattens_entries(mock_ydl_class):
    mock_ydl_class.return_value = _make_fake_ydl(
        {"entries": [{"id": "vid1"}, {"id": "vid2"}]}
    )
    assert get_channel_video_ids("https://www.youtube.com/@nome/videos") == [
        "vid1",
        "vid2",
    ]


@patch("app.extractor.yt_dlp.YoutubeDL")
def test_get_channel_video_ids_flattens_nested_playlist_entries(mock_ydl_class):
    mock_ydl_class.return_value = _make_fake_ydl(
        {
            "entries": [
                {
                    "_type": "playlist",
                    "entries": [{"id": "vid1"}, {"id": "vid2"}],
                }
            ]
        }
    )
    assert get_channel_video_ids("https://www.youtube.com/@nome/videos") == [
        "vid1",
        "vid2",
    ]


@patch("app.extractor.yt_dlp.YoutubeDL")
def test_get_channel_video_ids_empty_entries_raises(mock_ydl_class):
    mock_ydl_class.return_value = _make_fake_ydl({"entries": []})
    with pytest.raises(ChannelNotFoundError):
        get_channel_video_ids("https://www.youtube.com/@nome/videos")


@patch("app.extractor.yt_dlp.YoutubeDL")
def test_get_channel_video_ids_none_info_raises(mock_ydl_class):
    mock_ydl_class.return_value = _make_fake_ydl(None)
    with pytest.raises(ChannelNotFoundError):
        get_channel_video_ids("https://www.youtube.com/@nome/videos")


@patch("app.extractor.yt_dlp.YoutubeDL")
def test_get_channel_video_ids_download_error_raises(mock_ydl_class):
    import yt_dlp

    fake_ydl = MagicMock()
    fake_ydl.__enter__.return_value = fake_ydl
    fake_ydl.__exit__.return_value = False
    fake_ydl.extract_info.side_effect = yt_dlp.utils.DownloadError(
        "canal inexistente"
    )
    mock_ydl_class.return_value = fake_ydl

    with pytest.raises(ChannelNotFoundError):
        get_channel_video_ids("https://www.youtube.com/@nome/videos")


import yt_dlp

from app.extractor import get_video_details


@patch("app.extractor.yt_dlp.YoutubeDL")
def test_get_video_details_success(mock_ydl_class):
    mock_ydl_class.return_value = _make_fake_ydl(
        {"title": "Título", "description": "Desc", "upload_date": "20240115"}
    )
    assert get_video_details("vid1") == {
        "id": "vid1",
        "title": "Título",
        "description": "Desc",
        "upload_date": "20240115",
        "url": "https://www.youtube.com/watch?v=vid1",
    }


@patch("app.extractor.yt_dlp.YoutubeDL")
def test_get_video_details_missing_upload_date_returns_none(mock_ydl_class):
    mock_ydl_class.return_value = _make_fake_ydl({"title": "Título"})
    assert get_video_details("vid1") is None


@patch("app.extractor.time.sleep", return_value=None)
@patch("app.extractor.yt_dlp.YoutubeDL")
def test_get_video_details_retries_then_succeeds(mock_ydl_class, mock_sleep):
    fake_ydl = MagicMock()
    fake_ydl.__enter__.return_value = fake_ydl
    fake_ydl.__exit__.return_value = False
    fake_ydl.extract_info.side_effect = [
        yt_dlp.utils.DownloadError("rate limited"),
        {"title": "Título", "description": "Desc", "upload_date": "20240115"},
    ]
    mock_ydl_class.return_value = fake_ydl

    details = get_video_details("vid1")
    assert details["title"] == "Título"
    assert mock_sleep.call_count == 1


@patch("app.extractor.time.sleep", return_value=None)
@patch("app.extractor.yt_dlp.YoutubeDL")
def test_get_video_details_all_attempts_fail_returns_none(mock_ydl_class, mock_sleep):
    fake_ydl = MagicMock()
    fake_ydl.__enter__.return_value = fake_ydl
    fake_ydl.__exit__.return_value = False
    fake_ydl.extract_info.side_effect = yt_dlp.utils.DownloadError("rate limited")
    mock_ydl_class.return_value = fake_ydl

    assert get_video_details("vid1") is None
    assert mock_sleep.call_count == 1


from app.extractor import extract_channel


@patch("app.extractor.get_video_details")
@patch("app.extractor.get_channel_video_ids")
def test_extract_channel_filters_by_range_and_stops_at_first_older_video(
    mock_get_ids, mock_get_details
):
    mock_get_ids.return_value = ["new", "mid", "old", "ancient"]

    details_by_id = {
        "new": {
            "id": "new",
            "title": "Novo",
            "description": "",
            "upload_date": "20240301",
            "url": "u1",
        },
        "mid": {
            "id": "mid",
            "title": "Meio",
            "description": "",
            "upload_date": "20240201",
            "url": "u2",
        },
        "old": {
            "id": "old",
            "title": "Velho",
            "description": "",
            "upload_date": "20240101",
            "url": "u3",
        },
        "ancient": {
            "id": "ancient",
            "title": "Antigo",
            "description": "",
            "upload_date": "20231201",
            "url": "u4",
        },
    }
    mock_get_details.side_effect = lambda video_id: details_by_id[video_id]

    progress_calls = []
    results = extract_channel(
        "https://www.youtube.com/@nome/videos",
        start_date="2024-02-01",
        end_date="2024-03-31",
        on_progress=lambda processed, total: progress_calls.append((processed, total)),
    )

    assert [r["id"] for r in results] == ["new", "mid"]
    assert mock_get_details.call_count == 3
    assert progress_calls == [(1, 4), (2, 4), (3, 4)]


@patch("app.extractor.get_video_details")
@patch("app.extractor.get_channel_video_ids")
def test_extract_channel_no_date_bounds_returns_everything_with_details(
    mock_get_ids, mock_get_details
):
    mock_get_ids.return_value = ["a", "b"]
    mock_get_details.side_effect = lambda video_id: {
        "id": video_id,
        "title": video_id,
        "description": "",
        "upload_date": "20240101",
        "url": video_id,
    }

    results = extract_channel("https://www.youtube.com/@nome/videos", None, None)
    assert [r["id"] for r in results] == ["a", "b"]


@patch("app.extractor.get_video_details")
@patch("app.extractor.get_channel_video_ids")
def test_extract_channel_skips_videos_where_details_are_none(
    mock_get_ids, mock_get_details
):
    mock_get_ids.return_value = ["a", "b"]
    mock_get_details.side_effect = [None, {
        "id": "b",
        "title": "B",
        "description": "",
        "upload_date": "20240101",
        "url": "b",
    }]

    results = extract_channel("https://www.youtube.com/@nome/videos", None, None)
    assert [r["id"] for r in results] == ["b"]


def test_classify_playlist_url():
    url = "https://www.youtube.com/playlist?list=PL123"
    assert classify_source(url) == ("playlist", url)


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=abc123",
        "https://youtu.be/abc123",
        "https://www.youtube.com/shorts/abc123",
        "https://www.youtube.com/watch?v=abc123&list=PL123",
    ],
)
def test_classify_video_urls(url):
    kind, out = classify_source(url)
    assert kind == "video"
    assert out == url


@pytest.mark.parametrize(
    "raw", ["@canal", "canal", "https://www.youtube.com/@canal/videos"]
)
def test_classify_channel(raw):
    assert classify_source(raw) == ("channel", normalize_channel_url(raw))


@pytest.mark.parametrize("raw", ["https://evil.com/playlist?list=PL1", ""])
def test_classify_rejects_invalid(raw):
    with pytest.raises(ValueError):
        classify_source(raw)


from app.extractor import list_source_videos


@patch("app.extractor.yt_dlp.YoutubeDL")
def test_list_source_videos_playlist_returns_title_and_ids(mock_ydl_class):
    mock_ydl_class.return_value = _make_fake_ydl(
        {"title": "Minha Lista", "entries": [{"id": "a"}, {"id": "b"}]}
    )
    assert list_source_videos(
        "https://www.youtube.com/playlist?list=PL1", "playlist"
    ) == ("Minha Lista", ["a", "b"])


@patch("app.extractor.yt_dlp.YoutubeDL")
def test_list_source_videos_playlist_skips_none_entries(mock_ydl_class):
    mock_ydl_class.return_value = _make_fake_ydl(
        {"title": "L", "entries": [None, {"id": "a"}, None]}
    )
    _, ids = list_source_videos("https://www.youtube.com/playlist?list=PL1", "playlist")
    assert ids == ["a"]


@patch("app.extractor.yt_dlp.YoutubeDL")
def test_list_source_videos_channel_uses_uploader_as_title(mock_ydl_class):
    url = "https://www.youtube.com/@nome/videos"
    mock_ydl_class.return_value = _make_fake_ydl(
        {"uploader": "Up", "title": "Nome - Videos", "entries": [{"id": "a"}]}
    )
    assert list_source_videos(url, "channel") == ("Up", ["a"])

    mock_ydl_class.return_value = _make_fake_ydl(
        {"channel": "Ch", "uploader": "Up", "title": "T", "entries": [{"id": "a"}]}
    )
    assert list_source_videos(url, "channel")[0] == "Ch"

    mock_ydl_class.return_value = _make_fake_ydl(
        {"title": "T", "entries": [{"id": "a"}]}
    )
    assert list_source_videos(url, "channel")[0] == "T"


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=abc123&list=PLxyz",
        "https://youtu.be/abc123?si=x",
        "https://www.youtube.com/shorts/abc123",
    ],
)
@patch("app.extractor.yt_dlp.YoutubeDL")
def test_list_source_videos_video_kind_returns_single_id(mock_ydl_class, url):
    fake = _make_fake_ydl({"id": "abc123", "title": "Meu Video"})
    mock_ydl_class.return_value = fake
    assert list_source_videos(url, "video") == ("Meu Video", ["abc123"])
    called_url = fake.extract_info.call_args[0][0]
    assert called_url == "https://www.youtube.com/watch?v=abc123"
    assert "extract_flat" not in mock_ydl_class.call_args[0][0]


@patch("app.extractor.yt_dlp.YoutubeDL")
def test_list_source_videos_empty_raises_channel_not_found(mock_ydl_class):
    mock_ydl_class.return_value = _make_fake_ydl({"title": "L", "entries": []})
    with pytest.raises(ChannelNotFoundError):
        list_source_videos("https://www.youtube.com/playlist?list=PL1", "playlist")
