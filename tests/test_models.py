from app.models import ExtractRequest, JobStatusResponse, VideoItem


def test_extract_request_defaults_dates_to_none():
    req = ExtractRequest(channel="@nome")
    assert req.start_date is None
    assert req.end_date is None


def test_video_item_round_trip():
    item = VideoItem(
        id="v1",
        title="T",
        description="D",
        upload_date="20240101",
        url="https://www.youtube.com/watch?v=v1",
    )
    assert item.model_dump()["upload_date"] == "20240101"


def test_job_status_response_defaults_error_message_to_none():
    resp = JobStatusResponse(status="pending", processed=0, total=0)
    assert resp.error_message is None


def test_video_item_accepts_old_item_without_transcript_fields():
    from app.models import VideoItem

    v = VideoItem(id="a", title="t", description="d", upload_date="1", url="u")
    assert v.transcript is None and v.transcript_language is None
    assert v.transcript_status is None


def test_extract_request_include_transcript_defaults_false():
    from app.models import ExtractRequest

    assert ExtractRequest(channel="x").include_transcript is False
