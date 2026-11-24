import pytest

from app.extractor import classify_source, normalize_channel_url


def test_normalize_full_url_with_videos_suffix_unchanged():
    assert (
        normalize_channel_url("https://www.youtube.com/@name/videos")
        == "https://www.youtube.com/@name/videos"
    )


def test_normalize_full_url_without_suffix_appends_videos():
    assert (
        normalize_channel_url("https://www.youtube.com/@name")
        == "https://www.youtube.com/@name/videos"
    )


def test_normalize_full_url_with_other_tab_replaces_with_videos():
    assert (
        normalize_channel_url("https://www.youtube.com/@name/streams")
        == "https://www.youtube.com/@name/videos"
    )


def test_normalize_handle_with_at_builds_url():
    assert normalize_channel_url("@name") == "https://www.youtube.com/@name/videos"


def test_normalize_bare_name_builds_url():
    assert normalize_channel_url("name") == "https://www.youtube.com/@name/videos"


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
    assert get_channel_video_ids("https://www.youtube.com/@name/videos") == [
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
    assert get_channel_video_ids("https://www.youtube.com/@name/videos") == [
        "vid1",
        "vid2",
    ]


@patch("app.extractor.yt_dlp.YoutubeDL")
def test_get_channel_video_ids_empty_entries_raises(mock_ydl_class):
    mock_ydl_class.return_value = _make_fake_ydl({"entries": []})
    with pytest.raises(ChannelNotFoundError):
        get_channel_video_ids("https://www.youtube.com/@name/videos")


@patch("app.extractor.yt_dlp.YoutubeDL")
def test_get_channel_video_ids_none_info_raises(mock_ydl_class):
    mock_ydl_class.return_value = _make_fake_ydl(None)
    with pytest.raises(ChannelNotFoundError):
        get_channel_video_ids("https://www.youtube.com/@name/videos")


@patch("app.extractor.yt_dlp.YoutubeDL")
def test_get_channel_video_ids_download_error_raises(mock_ydl_class):
    import yt_dlp

    fake_ydl = MagicMock()
    fake_ydl.__enter__.return_value = fake_ydl
    fake_ydl.__exit__.return_value = False
    fake_ydl.extract_info.side_effect = yt_dlp.utils.DownloadError(
        "nonexistent channel"
    )
    mock_ydl_class.return_value = fake_ydl

    with pytest.raises(ChannelNotFoundError):
        get_channel_video_ids("https://www.youtube.com/@name/videos")


import yt_dlp

from app.extractor import get_video_details


@patch("app.extractor.yt_dlp.YoutubeDL")
def test_get_video_details_success(mock_ydl_class):
    mock_ydl_class.return_value = _make_fake_ydl(
        {"title": "Title", "description": "Desc", "upload_date": "20240115"}
    )
    assert get_video_details("vid1") == {
        "id": "vid1",
        "title": "Title",
        "description": "Desc",
        "upload_date": "20240115",
        "url": "https://www.youtube.com/watch?v=vid1",
    }


@patch("app.extractor.yt_dlp.YoutubeDL")
def test_get_video_details_missing_upload_date_returns_none(mock_ydl_class):
    mock_ydl_class.return_value = _make_fake_ydl({"title": "Title"})
    assert get_video_details("vid1") is None


@patch("app.extractor.time.sleep", return_value=None)
@patch("app.extractor.yt_dlp.YoutubeDL")
def test_get_video_details_retries_then_succeeds(mock_ydl_class, mock_sleep):
    fake_ydl = MagicMock()
    fake_ydl.__enter__.return_value = fake_ydl
    fake_ydl.__exit__.return_value = False
    fake_ydl.extract_info.side_effect = [
        yt_dlp.utils.DownloadError("rate limited"),
        {"title": "Title", "description": "Desc", "upload_date": "20240115"},
    ]
    mock_ydl_class.return_value = fake_ydl

    details = get_video_details("vid1")
    assert details["title"] == "Title"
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


from app.extractor import ExtractionResult, extract_source

CHANNEL = "https://www.youtube.com/@name/videos"


def _detail(video_id, upload_date="20240101"):
    return {
        "id": video_id,
        "title": video_id,
        "description": "",
        "upload_date": upload_date,
        "url": video_id,
    }


@patch("app.extractor.get_video_details")
@patch("app.extractor.list_source_videos")
def test_extract_channel_filters_by_range_and_stops_at_first_older_video(
    mock_list, mock_get_details
):
    mock_list.return_value = ("Canal", ["new", "mid", "old", "ancient"])
    details_by_id = {
        "new": _detail("new", "20240301"),
        "mid": _detail("mid", "20240201"),
        "old": _detail("old", "20240101"),
        "ancient": _detail("ancient", "20231201"),
    }
    mock_get_details.side_effect = lambda video_id, **kw: details_by_id[video_id]

    progress_calls = []
    result = extract_source(
        CHANNEL,
        "channel",
        "2024-02-01",
        "2024-03-31",
        False,
        on_progress=lambda processed, total: progress_calls.append((processed, total)),
    )

    assert isinstance(result, ExtractionResult)
    assert [r["id"] for r in result.videos] == ["new", "mid"]
    assert mock_get_details.call_count == 3
    assert progress_calls == [(1, 4), (2, 4), (3, 4)]


@patch("app.extractor.get_video_details")
@patch("app.extractor.list_source_videos")
def test_extract_channel_no_date_bounds_returns_everything_with_details(
    mock_list, mock_get_details
):
    mock_list.return_value = ("Canal", ["a", "b"])
    mock_get_details.side_effect = lambda video_id, **kw: _detail(video_id)

    result = extract_source(CHANNEL, "channel", None, None, False)
    assert [r["id"] for r in result.videos] == ["a", "b"]


@patch("app.extractor.get_video_details")
@patch("app.extractor.list_source_videos")
def test_extract_channel_skips_videos_where_details_are_none(
    mock_list, mock_get_details
):
    mock_list.return_value = ("Canal", ["a", "b"])
    mock_get_details.side_effect = [None, _detail("b")]

    result = extract_source(CHANNEL, "channel", None, None, False)
    assert [r["id"] for r in result.videos] == ["b"]


@patch("app.extractor.get_video_details")
@patch("app.extractor.list_source_videos")
def test_extract_source_playlist_does_not_break_on_older_video(
    mock_list, mock_get_details
):
    mock_list.return_value = ("Lista", ["a", "b", "c"])
    details_by_id = {
        "a": _detail("a", "20240301"),
        "b": _detail("b", "20230101"),
        "c": _detail("c", "20240201"),
    }
    mock_get_details.side_effect = lambda video_id, **kw: details_by_id[video_id]

    result = extract_source(
        "https://www.youtube.com/playlist?list=PL1",
        "playlist",
        "2024-01-01",
        None,
        False,
    )
    assert [r["id"] for r in result.videos] == ["a", "c"]
    assert mock_get_details.call_count == 3


@patch("app.extractor.get_video_details")
@patch("app.extractor.list_source_videos")
def test_extract_source_video_ignores_date_range(mock_list, mock_get_details):
    mock_list.return_value = ("Video", ["v"])
    mock_get_details.return_value = _detail("v", "20200101")

    result = extract_source(
        "https://www.youtube.com/watch?v=v",
        "video",
        "2024-01-01",
        "2024-12-31",
        False,
    )
    assert [r["id"] for r in result.videos] == ["v"]


@patch("app.extractor.get_video_details")
@patch("app.extractor.list_source_videos")
def test_extract_source_passes_include_transcript_through(mock_list, mock_get_details):
    mock_list.return_value = ("Canal", ["a"])
    mock_get_details.return_value = _detail("a")

    extract_source(CHANNEL, "channel", None, None, True)
    assert mock_get_details.call_args.kwargs["include_transcript"] is True
    mock_list.assert_called_once_with(CHANNEL, "channel")


@patch("app.extractor.get_video_details")
@patch("app.extractor.list_source_videos")
def test_extract_source_returns_source_title(mock_list, mock_get_details):
    mock_list.return_value = ("My Channel", ["a"])
    mock_get_details.return_value = _detail("a")

    result = extract_source(CHANNEL, "channel", None, None, False)
    assert result.source_title == "My Channel"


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
    "raw", ["@channel", "channel", "https://www.youtube.com/@channel/videos"]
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
    url = "https://www.youtube.com/@name/videos"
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


import json

from app.extractor import fetch_transcript, json3_to_text, pick_subtitle_track


def _track(url):
    return [{"ext": "vtt", "url": url + "-vtt"}, {"ext": "json3", "url": url}]


def test_pick_subtitle_track_prefers_manual_over_automatic():
    info = {
        "language": "en",
        "subtitles": {"en": _track("manual")},
        "automatic_captions": {"en-orig": _track("auto-orig"), "en": _track("auto")},
    }
    assert pick_subtitle_track(info) == ("en", "manual")


def test_pick_subtitle_track_falls_back_to_automatic_orig():
    info = {
        "language": "en",
        "subtitles": {},
        "automatic_captions": {"en-orig": _track("auto-orig"), "en": _track("auto")},
    }
    assert pick_subtitle_track(info) == ("en", "auto-orig")


def test_pick_subtitle_track_keeps_original_language_not_translation():
    info = {
        "language": "pt",
        "subtitles": {},
        "automatic_captions": {"en": _track("en-auto"), "pt": _track("pt-auto")},
    }
    assert pick_subtitle_track(info) == ("pt", "pt-auto")


def test_pick_subtitle_track_none_when_no_tracks():
    assert pick_subtitle_track({"language": "en"}) is None
    assert pick_subtitle_track({"subtitles": {}, "automatic_captions": {}}) is None
    info = {"language": "pt", "automatic_captions": {"en": _track("en-auto")}}
    assert pick_subtitle_track(info) is None


def test_json3_to_text_joins_segments_without_timestamps():
    data = {
        "events": [
            {"tStartMs": 0, "segs": [{"utf8": "Hello "}, {"utf8": "world."}]},
            {"tStartMs": 900},
            {"tStartMs": 1000, "segs": [{"utf8": "\n"}]},
            {"tStartMs": 2000, "segs": [{"utf8": "Second line."}]},
        ]
    }
    assert json3_to_text(data) == "Hello world. Second line."


def test_fetch_transcript_returns_none_on_error_or_invalid_json():
    info = {"language": "en", "subtitles": {"en": _track("u")}}
    ydl = MagicMock()
    ydl.urlopen.side_effect = RuntimeError("boom")
    assert fetch_transcript(ydl, info) == (None, None)

    ydl = MagicMock()
    ydl.urlopen.return_value.read.return_value = b"<html>"
    assert fetch_transcript(ydl, info) == (None, None)


def test_fetch_transcript_returns_text_and_language():
    info = {"language": "en", "subtitles": {"en": _track("u")}}
    ydl = MagicMock()
    body = {"events": [{"segs": [{"utf8": "Hi"}]}]}
    ydl.urlopen.return_value.read.return_value = json.dumps(body).encode()
    assert fetch_transcript(ydl, info) == ("Hi", "en")
    ydl.urlopen.assert_called_once_with("u")


@patch("app.extractor.yt_dlp.YoutubeDL")
def test_get_video_details_with_transcript_marks_ok(mock_ydl_class):
    fake = _make_fake_ydl(
        {
            "title": "T",
            "upload_date": "20240115",
            "language": "en",
            "subtitles": {"en": _track("u")},
        }
    )
    body = {"events": [{"segs": [{"utf8": "Hi there"}]}]}
    fake.urlopen.return_value.read.return_value = json.dumps(body).encode()
    mock_ydl_class.return_value = fake
    details = get_video_details("vid1", include_transcript=True)
    assert details["transcript"] == "Hi there"
    assert details["transcript_language"] == "en"
    assert details["transcript_status"] == "ok"


@patch("app.extractor.yt_dlp.YoutubeDL")
def test_get_video_details_with_transcript_unavailable(mock_ydl_class):
    mock_ydl_class.return_value = _make_fake_ydl(
        {"title": "T", "upload_date": "20240115", "language": "en"}
    )
    details = get_video_details("vid1", include_transcript=True)
    assert details["id"] == "vid1"
    assert details["transcript"] is None
    assert details["transcript_language"] is None
    assert details["transcript_status"] == "unavailable"


@patch("app.extractor.yt_dlp.YoutubeDL")
def test_get_video_details_without_transcript_has_no_transcript_keys(mock_ydl_class):
    mock_ydl_class.return_value = _make_fake_ydl(
        {"title": "T", "upload_date": "20240115", "language": "en"}
    )
    details = get_video_details("vid1")
    assert not any(k.startswith("transcript") for k in details)


def test_json3_to_text_separates_events_without_whitespace():
    data = {
        "events": [
            {"segs": [{"utf8": "Hello world."}]},
            {"segs": [{"utf8": "Second line."}]},
        ]
    }
    assert json3_to_text(data) == "Hello world. Second line."


@patch("app.extractor.list_source_videos")
@patch("app.extractor.yt_dlp.YoutubeDL")
def test_extract_source_playlist_skips_subtitle_fetch_for_out_of_range(
    mock_ydl_class, mock_list
):
    mock_list.return_value = ("Lista", ["old", "new"])
    infos = {
        "old": {"title": "O", "upload_date": "20230101", "language": "en",
                "subtitles": {"en": _track("u")}},
        "new": {"title": "N", "upload_date": "20240301", "language": "en",
                "subtitles": {"en": _track("u")}},
    }
    fake = MagicMock()
    fake.__enter__.return_value = fake
    fake.extract_info.side_effect = lambda url, download=False: infos[url.split("=")[-1]]
    body = {"events": [{"segs": [{"utf8": "Hi"}]}]}
    fake.urlopen.return_value.read.return_value = json.dumps(body).encode()
    mock_ydl_class.return_value = fake

    result = extract_source(
        "https://www.youtube.com/playlist?list=PL1", "playlist", "2024-01-01", None, True
    )
    assert [v["id"] for v in result.videos] == ["new"]
    assert result.videos[0]["transcript"] == "Hi"
    assert fake.urlopen.call_count == 1


# --- Original language in automatically dubbed videos (multiple audio tracks) ---

TLANG_URL = "https://www.youtube.com/api/timedtext?lang=ar&kind=asr&tlang=en"


def _dubbed_info(**overrides):
    # Real-world snapshot: `language` points to the dub ("ar"); the original audio
    # is English and only appears in the audio format note.
    info = {
        "language": "ar",
        "formats": [
            {"acodec": "mp4a", "language": "en-US",
             "format_note": "English (US) original (default), low"},
            {"acodec": "mp4a", "language": "ar", "format_note": "Arabic"},
            {"acodec": "none", "language": None, "format_note": "1080p"},
        ],
        "subtitles": {},
        "automatic_captions": {
            "ar-orig": _track("ar-asr"),
            "en-orig": _track("en-asr"),
            "en": _track(TLANG_URL),
            "ar": _track("ar-asr"),
        },
    }
    info.update(overrides)
    return info


def test_pick_subtitle_track_uses_original_audio_language_for_dubbed_video():
    assert pick_subtitle_track(_dubbed_info()) == ("en", "en-asr")


def test_pick_subtitle_track_dubbed_video_prefers_manual_with_suffixed_key():
    info = _dubbed_info(subtitles={"en-j3PyPqV-e1s": _track("manual-en")})
    assert pick_subtitle_track(info) == ("en", "manual-en")


def test_pick_subtitle_track_never_returns_a_machine_translation():
    info = _dubbed_info()
    del info["automatic_captions"]["en-orig"]
    assert pick_subtitle_track(info) is None


def test_pick_subtitle_track_portuguese_video_stays_portuguese():
    info = {
        "language": "pt",
        "subtitles": {},
        "automatic_captions": {"pt-orig": _track("pt-asr"), "en": _track(TLANG_URL)},
    }
    assert pick_subtitle_track(info) == ("pt", "pt-asr")


def test_pick_subtitle_track_regional_original_language_matches_base_code():
    info = {
        "language": "ar",
        "formats": [{"acodec": "mp4a", "language": "pt-BR",
                     "format_note": "Portuguese (Brazil) original (default)"}],
        "subtitles": {"pt-BR": _track("manual-pt")},
        "automatic_captions": {},
    }
    assert pick_subtitle_track(info) == ("pt", "manual-pt")


@patch("app.extractor.get_video_details")
@patch("app.extractor.list_source_videos")
def test_extract_source_reports_skipped_videos_with_links(mock_list, mock_get_details):
    mock_list.return_value = ("Lista", ["priv", "ok", "priv2"])
    mock_get_details.side_effect = lambda video_id, **kw: (
        _detail(video_id) if video_id == "ok" else None
    )

    result = extract_source("https://www.youtube.com/playlist?list=PL1", "playlist", None, None, False)

    assert [v["id"] for v in result.videos] == ["ok"]
    assert result.skipped == [
        {"id": "priv", "url": "https://www.youtube.com/watch?v=priv"},
        {"id": "priv2", "url": "https://www.youtube.com/watch?v=priv2"},
    ]


@patch("app.extractor.get_video_details")
@patch("app.extractor.list_source_videos")
def test_extract_source_out_of_range_videos_are_not_reported_as_skipped(
    mock_list, mock_get_details
):
    mock_list.return_value = ("Lista", ["old", "new"])
    details = {"old": _detail("old", "20200101"), "new": _detail("new", "20240601")}
    mock_get_details.side_effect = lambda video_id, **kw: details[video_id]

    result = extract_source(
        "https://www.youtube.com/playlist?list=PL1", "playlist", "2024-01-01", None, False
    )

    assert [v["id"] for v in result.videos] == ["new"]
    assert result.skipped == []
