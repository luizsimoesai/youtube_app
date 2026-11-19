import asyncio
import time

from app.extractor import ChannelNotFoundError, ExtractionResult
from app.jobs import JobRecord, JobStore


def test_create_job_returns_id_with_pending_status():
    store = JobStore(extract_fn=lambda *a, **k: ExtractionResult('', []))
    job_id = store.create_job("https://www.youtube.com/@nome/videos", "channel", None, None)
    job = store.get(job_id)
    assert job is not None
    assert job.status == "pending"
    assert job.processed == 0
    assert job.total == 0


def test_get_unknown_job_returns_none():
    store = JobStore(extract_fn=lambda *a, **k: ExtractionResult('', []))
    assert store.get("does-not-exist") is None


def test_run_job_success_updates_status_and_results():
    def fake_extract(url, kind, start_date, end_date, include_transcript, on_progress):
        on_progress(1, 1)
        return ExtractionResult(
            "Fonte",
            [
                {
                    "id": "v1",
                    "title": "T",
                    "description": "D",
                    "upload_date": "20240101",
                    "url": "u",
                }
            ],
        )

    store = JobStore(extract_fn=fake_extract)
    job_id = store.create_job("https://www.youtube.com/@nome/videos", "channel", None, None)

    asyncio.run(store._run_job(job_id))

    job = store.get(job_id)
    assert job.status == "done"
    assert job.processed == 1
    assert job.total == 1
    assert job.results[0]["title"] == "T"
    assert job.source_title == "Fonte"
    assert job.finished_at is not None


def test_run_job_channel_not_found_sets_error_status():
    def failing_extract(*args, **kwargs):
        raise ChannelNotFoundError("Canal não encontrado.")

    store = JobStore(extract_fn=failing_extract)
    job_id = store.create_job("https://www.youtube.com/@nome/videos", "channel", None, None)

    asyncio.run(store._run_job(job_id))

    job = store.get(job_id)
    assert job.status == "error"
    assert job.error_message == "Canal não encontrado."


def test_run_job_unexpected_exception_sets_error_status():
    def failing_extract(*args, **kwargs):
        raise RuntimeError("boom")

    store = JobStore(extract_fn=failing_extract)
    job_id = store.create_job("https://www.youtube.com/@nome/videos", "channel", None, None)

    asyncio.run(store._run_job(job_id))

    job = store.get(job_id)
    assert job.status == "error"
    assert "boom" in job.error_message


def test_sweep_expired_removes_only_old_finished_jobs():
    store = JobStore(extract_fn=lambda *a, **k: ExtractionResult('', []))
    old_job_id = store.create_job("url1", "channel", None, None)
    recent_job_id = store.create_job("url2", "channel", None, None)
    running_job_id = store.create_job("url3", "channel", None, None)

    store.get(old_job_id).status = "done"
    store.get(old_job_id).finished_at = time.time() - 7200

    store.get(recent_job_id).status = "done"
    store.get(recent_job_id).finished_at = time.time()

    store.get(running_job_id).status = "running"
    store.get(running_job_id).finished_at = None

    store.sweep_expired()

    assert store.get(old_job_id) is None
    assert store.get(recent_job_id) is not None
    assert store.get(running_job_id) is not None
