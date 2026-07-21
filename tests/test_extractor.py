import pytest

from app.extractor import normalize_channel_url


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
