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
