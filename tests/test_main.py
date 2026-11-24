from pathlib import Path
import threading
import time

from fastapi.testclient import TestClient

from app.extractor import ChannelNotFoundError, ExtractionResult
from app.jobs import JobRecord, job_store
from app.main import app


def fake_extract_success(url, kind, start_date, end_date, include_transcript, on_progress):
    on_progress(1, 1)
    return ExtractionResult(
        "Canal",
        [
            {
                "id": "abc123",
                "title": "Video 1",
                "description": "Test description",
                "upload_date": "20240115",
                "url": "https://www.youtube.com/watch?v=abc123",
            }
        ],
    )


def _wait_for_status(client, job_id, target_status, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        response = client.get(f"/api/status/{job_id}")
        if response.json()["status"] == target_status:
            return response.json()
        time.sleep(0.1)
    raise AssertionError(f"job {job_id} did not reach '{target_status}' in time")


def test_extract_flow_end_to_end():
    job_store._extract_fn = fake_extract_success
    with TestClient(app) as client:
        response = client.post(
            "/api/extract",
            json={"channel": "@somechannel", "start_date": None, "end_date": None},
        )
        assert response.status_code == 200
        job_id = response.json()["job_id"]

        _wait_for_status(client, job_id, "done")

        results_response = client.get(f"/api/results/{job_id}")
        assert results_response.status_code == 200
        assert results_response.json()[0]["title"] == "Video 1"


def test_extract_invalid_channel_returns_422():
    with TestClient(app) as client:
        response = client.post(
            "/api/extract",
            json={"channel": "   ", "start_date": None, "end_date": None},
        )
        assert response.status_code == 422


def test_extract_channel_not_found_surfaces_as_error_status():
    def failing_extract(url, kind, start_date, end_date, include_transcript, on_progress):
        raise ChannelNotFoundError(
            "Channel not found. Check the name/handle and try again."
        )

    job_store._extract_fn = failing_extract
    with TestClient(app) as client:
        response = client.post(
            "/api/extract",
            json={"channel": "@nonexistentchannel", "start_date": None, "end_date": None},
        )
        job_id = response.json()["job_id"]

        status = _wait_for_status(client, job_id, "error")
        assert "not found" in status["error_message"]


def test_status_unknown_job_returns_404():
    with TestClient(app) as client:
        response = client.get("/api/status/does-not-exist")
        assert response.status_code == 404


def test_results_unknown_job_returns_404():
    with TestClient(app) as client:
        response = client.get("/api/results/does-not-exist")
        assert response.status_code == 404


def test_results_job_not_done_returns_409():
    job_store._jobs["pending-job"] = JobRecord(
        job_id="pending-job",
        channel_url="https://www.youtube.com/@name/videos",
        start_date=None,
        end_date=None,
        status="pending",
    )
    with TestClient(app) as client:
        response = client.get("/api/results/pending-job")
        assert response.status_code == 409


def test_export_json_and_csv():
    job_store._jobs["done-job"] = JobRecord(
        job_id="done-job",
        channel_url="https://www.youtube.com/@name/videos",
        start_date=None,
        end_date=None,
        status="done",
        results=[
            {
                "id": "abc123",
                "title": "Video 1",
                "description": "Desc",
                "upload_date": "20240115",
                "url": "https://www.youtube.com/watch?v=abc123",
            }
        ],
    )
    with TestClient(app) as client:
        json_response = client.get("/api/export/done-job?format=json")
        assert json_response.status_code == 200
        assert json_response.json()[0]["id"] == "abc123"
        assert "attachment" in json_response.headers["content-disposition"]

        csv_response = client.get("/api/export/done-job?format=csv")
        assert csv_response.status_code == 200
        assert "Video 1" in csv_response.text
        assert "attachment" in csv_response.headers["content-disposition"]


def test_export_csv_neutralizes_formula_injection_but_json_stays_raw():
    malicious_title = "=cmd|' /C calc'!A1"
    job_store._jobs["formula-job"] = JobRecord(
        job_id="formula-job",
        channel_url="https://www.youtube.com/@name/videos",
        start_date=None,
        end_date=None,
        status="done",
        results=[
            {
                "id": "abc123",
                "title": malicious_title,
                "description": "Desc",
                "upload_date": "20240115",
                "url": "https://www.youtube.com/watch?v=abc123",
            }
        ],
    )
    with TestClient(app) as client:
        csv_response = client.get("/api/export/formula-job?format=csv")
        assert csv_response.status_code == 200
        assert f"'{malicious_title}" in csv_response.text
        assert malicious_title not in csv_response.text.replace(
            f"'{malicious_title}", ""
        )

        json_response = client.get("/api/export/formula-job?format=json")
        assert json_response.status_code == 200
        assert json_response.json()[0]["title"] == malicious_title


def test_extract_malformed_start_date_returns_422():
    with TestClient(app) as client:
        response = client.post(
            "/api/extract",
            json={"channel": "@somechannel", "start_date": "garbage", "end_date": None},
        )
        assert response.status_code == 422


def test_extract_malformed_end_date_returns_422():
    with TestClient(app) as client:
        response = client.post(
            "/api/extract",
            json={"channel": "@somechannel", "start_date": None, "end_date": "31-12-2024"},
        )
        assert response.status_code == 422


def test_extract_valid_dates_accepted():
    job_store._extract_fn = fake_extract_success
    with TestClient(app) as client:
        response = client.post(
            "/api/extract",
            json={
                "channel": "@somechannel",
                "start_date": "2024-01-01",
                "end_date": "2024-12-31",
            },
        )
        assert response.status_code == 200


def test_export_invalid_format_returns_422():
    job_store._jobs["done-job-2"] = JobRecord(
        job_id="done-job-2",
        channel_url="https://www.youtube.com/@name/videos",
        start_date=None,
        end_date=None,
        status="done",
        results=[],
    )
    with TestClient(app) as client:
        response = client.get("/api/export/done-job-2?format=xml")
        assert response.status_code == 422


def test_jobs_are_serialized_single_worker():
    started_event = threading.Event()
    release_event = threading.Event()

    def blocking_extract(url, kind, start_date, end_date, include_transcript, on_progress):
        started_event.set()
        release_event.wait(timeout=5.0)
        return ExtractionResult('', [])

    def fast_extract(url, kind, start_date, end_date, include_transcript, on_progress):
        return ExtractionResult('', [])

    job_store._extract_fn = blocking_extract
    with TestClient(app) as client:
        response1 = client.post(
            "/api/extract",
            json={"channel": "@channel1", "start_date": None, "end_date": None},
        )
        job1_id = response1.json()["job_id"]

        assert started_event.wait(timeout=5.0), "job 1 nunca iniciou a tempo"

        job_store._extract_fn = fast_extract
        response2 = client.post(
            "/api/extract",
            json={"channel": "@channel2", "start_date": None, "end_date": None},
        )
        job2_id = response2.json()["job_id"]

        # Job 1 is mid-flight (blocked) and job 2 must still be queued, not running.
        status1 = client.get(f"/api/status/{job1_id}").json()
        status2 = client.get(f"/api/status/{job2_id}").json()
        assert status1["status"] == "running"
        assert status2["status"] == "pending"

        release_event.set()

        _wait_for_status(client, job1_id, "done")
        _wait_for_status(client, job2_id, "done")


def test_index_page_served():
    with TestClient(app) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]


def _fake_with_transcript(url, kind, start_date, end_date, include_transcript, on_progress):
    on_progress(1, 1)
    return ExtractionResult(
        "Minha Playlist",
        [
            {
                "id": "abc123",
                "title": "Video 1",
                "description": "d",
                "upload_date": "20240115",
                "url": "https://www.youtube.com/watch?v=abc123",
                "transcript": "text",
                "transcript_language": "pt",
            }
        ],
    )


def test_extract_playlist_url_is_accepted_and_kind_is_playlist():
    seen = {}

    def fake(url, kind, start_date, end_date, include_transcript, on_progress):
        seen["kind"] = kind
        return ExtractionResult("P", [])

    job_store._extract_fn = fake
    with TestClient(app) as client:
        response = client.post(
            "/api/extract",
            json={"channel": "https://www.youtube.com/playlist?list=PLabc123"},
        )
        assert response.status_code == 200
        status = _wait_for_status(client, response.json()["job_id"], "done")
    assert seen["kind"] == "playlist"
    assert status["source_kind"] == "playlist"


def test_extract_with_transcript_writes_folder_and_exposes_output_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTPUTS_DIR", str(tmp_path))
    job_store._extract_fn = _fake_with_transcript
    with TestClient(app) as client:
        response = client.post(
            "/api/extract",
            json={
                "channel": "https://www.youtube.com/playlist?list=PLabc123",
                "include_transcript": True,
            },
        )
        job_id = response.json()["job_id"]
        status = _wait_for_status(client, job_id, "done")
        results = client.get(f"/api/results/{job_id}").json()
    assert status["output_dir"] is not None
    assert Path(status["output_dir"]).is_dir()
    assert str(tmp_path) in status["output_dir"]
    assert results[0]["transcript"] == "text"
    assert results[0]["transcript_language"] == "pt"


def test_extract_without_transcript_creates_no_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTPUTS_DIR", str(tmp_path))
    job_store._extract_fn = fake_extract_success
    with TestClient(app) as client:
        response = client.post(
            "/api/extract", json={"channel": "https://www.youtube.com/@channel"}
        )
        status = _wait_for_status(client, response.json()["job_id"], "done")
    assert status["output_dir"] is None
    assert list(tmp_path.iterdir()) == []


def test_folder_write_failure_sets_error_but_keeps_results(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTPUTS_DIR", str(tmp_path))

    def boom(*args, **kwargs):
        raise OSError("disco cheio")

    monkeypatch.setattr("app.jobs.write_output_folder", boom)
    job_store._extract_fn = _fake_with_transcript
    with TestClient(app) as client:
        response = client.post(
            "/api/extract",
            json={"channel": "https://www.youtube.com/@channel", "include_transcript": True},
        )
        job_id = response.json()["job_id"]
        status = _wait_for_status(client, job_id, "done")
        results = client.get(f"/api/results/{job_id}")
    assert status["output_dir"] is None
    assert status["error_message"]
    assert "disco cheio" in status["error_message"]
    assert results.status_code == 200
    assert len(results.json()) == 1


def test_extract_rejects_non_youtube_playlist_host_422():
    with TestClient(app) as client:
        response = client.post(
            "/api/extract",
            json={"channel": "https://evil.com/playlist?list=PLabc123"},
        )
    assert response.status_code == 422


def test_status_exposes_skipped_videos(monkeypatch, tmp_path):
    monkeypatch.setenv("OUTPUTS_DIR", str(tmp_path))
    skipped = [{"id": "priv1", "url": "https://www.youtube.com/watch?v=priv1"}]

    def fake_extract(url, kind, start_date, end_date, include_transcript, on_progress):
        on_progress(2, 2)
        return ExtractionResult("Lista", [], skipped=skipped)

    job_store._extract_fn = fake_extract
    with TestClient(app) as client:
        job_id = client.post(
            "/api/extract",
            json={"channel": "https://www.youtube.com/playlist?list=PL1", "include_transcript": True},
        ).json()["job_id"]
        data = _wait_for_status(client, job_id, "done")

    assert data["skipped"] == skipped
    index = (next(tmp_path.iterdir()) / "index.md").read_text(encoding="utf-8")
    assert "https://www.youtube.com/watch?v=priv1" in index


def test_status_skipped_defaults_to_empty_list():
    job_store._extract_fn = fake_extract_success
    with TestClient(app) as client:
        job_id = client.post("/api/extract", json={"channel": "@channel"}).json()["job_id"]
        data = _wait_for_status(client, job_id, "done")

    assert data["skipped"] == []
