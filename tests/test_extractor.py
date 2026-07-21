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
