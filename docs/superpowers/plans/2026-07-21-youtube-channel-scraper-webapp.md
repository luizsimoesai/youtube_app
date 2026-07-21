# YouTube Channel Scraper Web App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a FastAPI web app that lets a user enter a YouTube channel and a date range, and get back titles/descriptions/upload dates/URLs of that channel's videos in the range, extracted via `yt-dlp` (no official YouTube Data API), with background processing, polling-based progress, and JSON/CSV export.

**Architecture:** A FastAPI backend (`app/main.py`) exposes four JSON endpoints backed by an in-memory, single-worker job queue (`app/jobs.py`) that runs the actual `yt-dlp` scraping (`app/extractor.py`) in a background thread per job. A plain HTML/CSS/JS frontend (`app/static/`) posts to `/api/extract`, polls `/api/status/{job_id}`, then renders `/api/results/{job_id}` and links to `/api/export/{job_id}`.

**Tech Stack:** Python 3.12+, FastAPI, Uvicorn, yt-dlp, pytest, httpx (for `TestClient`). No database, no auth, no JS framework/build step.

## Global Constraints

- Python >= 3.12 (already pinned in `pyproject.toml` / `.python-version`).
- No use of the official YouTube Data API — extraction only via `yt-dlp`.
- Exactly one extraction job runs at a time; additional jobs queue as `pending` (FIFO).
- Job results are in-memory only; no database. Jobs expire 1 hour after reaching `done`/`error`.
- Per-video detail fetch retries at most once more on failure (2 attempts total), with a 2-second backoff between attempts; a video that still fails is skipped, not fatal to the job.
- Progress is surfaced via polling (`GET /api/status/{job_id}`), not SSE.
- No authentication, no video downloads — metadata only (title, description, upload_date, url).
- `requirements.txt` must exist for plain-pip users; `pyproject.toml` remains the source of truth for `uv` users.

---

### Task 1: Project scaffolding + Pydantic models

**Files:**
- Modify: `pyproject.toml`
- Create: `requirements.txt`
- Create: `app/__init__.py`
- Create: `app/static/.gitkeep`
- Create: `app/models.py`
- Test: `tests/test_models.py`

**Interfaces:**
- Produces: `ExtractRequest(channel: str, start_date: str | None, end_date: str | None)`, `ExtractResponse(job_id: str)`, `JobStatusResponse(status: Literal["pending","running","done","error"], processed: int, total: int, error_message: str | None)`, `VideoItem(id: str, title: str, description: str, upload_date: str, url: str)` — all `pydantic.BaseModel` subclasses in `app/models.py`, used by every later task.

- [ ] **Step 1: Update `pyproject.toml` with real dependencies**

Replace the contents of `pyproject.toml` with:

```toml
[project]
name = "youtube-app"
version = "0.1.0"
description = "Web app para extrair metadados de vídeos de canais do YouTube via yt-dlp"
readme = "README.md"
requires-python = ">=3.12"
dependencies = [
    "fastapi>=0.115",
    "uvicorn[standard]>=0.32",
    "yt-dlp>=2024.10.7",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "httpx>=0.27",
]
```

- [ ] **Step 2: Create `requirements.txt`**

```
fastapi>=0.115
uvicorn[standard]>=0.32
yt-dlp>=2024.10.7
pytest>=8.3
httpx>=0.27
```

- [ ] **Step 3: Create the `app` package and static directory placeholder**

Create `app/__init__.py` (empty file).

Create `app/static/.gitkeep` (empty file) — this makes the `app/static` directory exist so `StaticFiles(directory=...)` in Task 7 doesn't fail at import time.

- [ ] **Step 4: Install dependencies**

Run: `uv sync`
Expected: dependency resolution succeeds, `.venv` updated with fastapi/uvicorn/yt-dlp/pytest/httpx installed.

- [ ] **Step 5: Write the failing test for models**

Create `tests/test_models.py`:

```python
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
```

- [ ] **Step 6: Run test to verify it fails**

Run: `uv run pytest tests/test_models.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models'`

- [ ] **Step 7: Implement `app/models.py`**

```python
from typing import Literal, Optional

from pydantic import BaseModel


class ExtractRequest(BaseModel):
    channel: str
    start_date: Optional[str] = None
    end_date: Optional[str] = None


class ExtractResponse(BaseModel):
    job_id: str


JobStatus = Literal["pending", "running", "done", "error"]


class JobStatusResponse(BaseModel):
    status: JobStatus
    processed: int
    total: int
    error_message: Optional[str] = None


class VideoItem(BaseModel):
    id: str
    title: str
    description: str
    upload_date: str
    url: str
```

- [ ] **Step 8: Run test to verify it passes**

Run: `uv run pytest tests/test_models.py -v`
Expected: 3 passed

- [ ] **Step 9: Commit**

```bash
git add pyproject.toml requirements.txt app/__init__.py app/static/.gitkeep app/models.py tests/test_models.py
git commit -m "feat: scaffold project and add API schemas"
```

---

### Task 2: Channel URL normalization

**Files:**
- Create: `app/extractor.py`
- Test: `tests/test_extractor.py`

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces: `normalize_channel_url(raw: str) -> str` (raises `ValueError` on blank input) — used by `app/main.py` (Task 7).

- [ ] **Step 1: Write the failing tests**

Create `tests/test_extractor.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_extractor.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.extractor'`

- [ ] **Step 3: Implement `normalize_channel_url` in `app/extractor.py`**

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_extractor.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add app/extractor.py tests/test_extractor.py
git commit -m "feat: normalize channel input into a /videos URL"
```

---

### Task 3: Channel video ID listing

**Files:**
- Modify: `app/extractor.py`
- Modify: `tests/test_extractor.py`

**Interfaces:**
- Consumes: nothing new.
- Produces: `class ChannelNotFoundError(Exception)`, `get_channel_video_ids(channel_url: str) -> list[str]` (raises `ChannelNotFoundError` if the channel can't be reached or has no videos) — used by `extract_channel` (Task 5) and by `app/jobs.py` error handling (Task 6).

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_extractor.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_extractor.py -v`
Expected: FAIL with `ImportError: cannot import name 'ChannelNotFoundError'`

- [ ] **Step 3: Implement in `app/extractor.py`**

Add near the top of the file:

```python
import yt_dlp
```

Add after `normalize_channel_url`:

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_extractor.py -v`
Expected: 10 passed

- [ ] **Step 5: Commit**

```bash
git add app/extractor.py tests/test_extractor.py
git commit -m "feat: list channel video ids via yt-dlp flat extraction"
```

---

### Task 4: Video details with retry

**Files:**
- Modify: `app/extractor.py`
- Modify: `tests/test_extractor.py`

**Interfaces:**
- Consumes: nothing new.
- Produces: `get_video_details(video_id: str, retries: int = 1, backoff_seconds: float = 2.0) -> dict | None` returning `{"id", "title", "description", "upload_date", "url"}` or `None` if all attempts fail or the video has no `upload_date` — used by `extract_channel` (Task 5).

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_extractor.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_extractor.py -v`
Expected: FAIL with `ImportError: cannot import name 'get_video_details'`

- [ ] **Step 3: Implement in `app/extractor.py`**

Add near the top of the file:

```python
import time
from typing import Optional
```

Add after `get_channel_video_ids`:

```python
def _get_video_details_once(video_id: str) -> Optional[dict]:
    url = f"https://www.youtube.com/watch?v={video_id}"
    ydl_opts = {
        "quiet": True,
        "skip_download": True,
        "ignoreerrors": True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)

    if not info or not info.get("upload_date"):
        return None

    return {
        "id": video_id,
        "title": info.get("title") or "",
        "description": info.get("description") or "",
        "upload_date": info["upload_date"],
        "url": url,
    }


def get_video_details(
    video_id: str, retries: int = 1, backoff_seconds: float = 2.0
) -> Optional[dict]:
    attempts = retries + 1
    for attempt in range(attempts):
        try:
            return _get_video_details_once(video_id)
        except Exception:
            if attempt < attempts - 1:
                time.sleep(backoff_seconds)
    return None
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_extractor.py -v`
Expected: 14 passed

- [ ] **Step 5: Commit**

```bash
git add app/extractor.py tests/test_extractor.py
git commit -m "feat: fetch video details with retry-with-backoff on failure"
```

---

### Task 5: Channel extraction orchestrator (date filtering + early stop)

**Files:**
- Modify: `app/extractor.py`
- Modify: `tests/test_extractor.py`

**Interfaces:**
- Consumes: `get_channel_video_ids`, `get_video_details` (Tasks 3–4).
- Produces: `extract_channel(channel_url: str, start_date: str | None, end_date: str | None, on_progress: Callable[[int, int], None] | None = None) -> list[dict]` — used by `app/jobs.py` (Task 6) as the injectable `extract_fn`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_extractor.py`:

```python
from app.extractor import extract_channel


@patch("app.extractor.get_video_details")
@patch("app.extractor.get_channel_video_ids")
def test_extract_channel_filters_by_range_and_stops_at_first_older_video(
    mock_get_ids, mock_get_details
):
    mock_get_ids.return_value = ["new", "mid", "old"]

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
    assert progress_calls == [(1, 3), (2, 3), (3, 3)]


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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_extractor.py -v`
Expected: FAIL with `ImportError: cannot import name 'extract_channel'`

- [ ] **Step 3: Implement in `app/extractor.py`**

Add near the top of the file:

```python
from datetime import datetime
from typing import Callable
```

Add at the end of the file:

```python
def _parse_date_boundary(date_str: Optional[str]) -> Optional[datetime]:
    if not date_str:
        return None
    return datetime.strptime(date_str, "%Y-%m-%d")


def extract_channel(
    channel_url: str,
    start_date: Optional[str],
    end_date: Optional[str],
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> list[dict]:
    start_dt = _parse_date_boundary(start_date)
    end_dt = _parse_date_boundary(end_date)

    video_ids = get_channel_video_ids(channel_url)
    total = len(video_ids)
    results: list[dict] = []

    for index, video_id in enumerate(video_ids, start=1):
        details = get_video_details(video_id)
        if on_progress:
            on_progress(index, total)

        if not details:
            continue

        video_dt = datetime.strptime(details["upload_date"], "%Y%m%d")

        if start_dt and video_dt < start_dt:
            # A listagem do canal é cronológica decrescente: a partir daqui
            # todos os vídeos restantes são ainda mais antigos.
            break

        if end_dt and video_dt > end_dt:
            continue

        results.append(details)

    return results
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_extractor.py -v`
Expected: 17 passed

- [ ] **Step 5: Commit**

```bash
git add app/extractor.py tests/test_extractor.py
git commit -m "feat: orchestrate channel extraction with date filtering and early stop"
```

---

### Task 6: In-memory job store, single-worker queue, and TTL sweep

**Files:**
- Create: `app/jobs.py`
- Test: `tests/test_jobs.py`

**Interfaces:**
- Consumes: `extract_channel` (Task 5, as default `extract_fn`), `ChannelNotFoundError` (Task 3).
- Produces: `@dataclass JobRecord(job_id, channel_url, start_date, end_date, status="pending", processed=0, total=0, results=[], error_message=None, finished_at=None)`; `class JobStore(extract_fn=extract_channel)` with `create_job(channel_url, start_date, end_date) -> str`, `get(job_id) -> JobRecord | None`, `async worker_loop()`, `async _run_job(job_id)`, `async sweep_loop()`, `sweep_expired()`; module-level singleton `job_store = JobStore()` — used by `app/main.py` (Task 7).

- [ ] **Step 1: Write the failing tests**

Create `tests/test_jobs.py`:

```python
import asyncio
import time

from app.extractor import ChannelNotFoundError
from app.jobs import JobRecord, JobStore


def test_create_job_returns_id_with_pending_status():
    store = JobStore(extract_fn=lambda *a, **k: [])
    job_id = store.create_job("https://www.youtube.com/@nome/videos", None, None)
    job = store.get(job_id)
    assert job is not None
    assert job.status == "pending"
    assert job.processed == 0
    assert job.total == 0


def test_get_unknown_job_returns_none():
    store = JobStore(extract_fn=lambda *a, **k: [])
    assert store.get("does-not-exist") is None


def test_run_job_success_updates_status_and_results():
    def fake_extract(channel_url, start_date, end_date, on_progress):
        on_progress(1, 1)
        return [
            {
                "id": "v1",
                "title": "T",
                "description": "D",
                "upload_date": "20240101",
                "url": "u",
            }
        ]

    store = JobStore(extract_fn=fake_extract)
    job_id = store.create_job("https://www.youtube.com/@nome/videos", None, None)

    asyncio.run(store._run_job(job_id))

    job = store.get(job_id)
    assert job.status == "done"
    assert job.processed == 1
    assert job.total == 1
    assert job.results[0]["title"] == "T"
    assert job.finished_at is not None


def test_run_job_channel_not_found_sets_error_status():
    def failing_extract(*args, **kwargs):
        raise ChannelNotFoundError("Canal não encontrado.")

    store = JobStore(extract_fn=failing_extract)
    job_id = store.create_job("https://www.youtube.com/@nome/videos", None, None)

    asyncio.run(store._run_job(job_id))

    job = store.get(job_id)
    assert job.status == "error"
    assert job.error_message == "Canal não encontrado."


def test_run_job_unexpected_exception_sets_error_status():
    def failing_extract(*args, **kwargs):
        raise RuntimeError("boom")

    store = JobStore(extract_fn=failing_extract)
    job_id = store.create_job("https://www.youtube.com/@nome/videos", None, None)

    asyncio.run(store._run_job(job_id))

    job = store.get(job_id)
    assert job.status == "error"
    assert "boom" in job.error_message


def test_sweep_expired_removes_only_old_finished_jobs():
    store = JobStore(extract_fn=lambda *a, **k: [])
    old_job_id = store.create_job("url1", None, None)
    recent_job_id = store.create_job("url2", None, None)
    running_job_id = store.create_job("url3", None, None)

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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_jobs.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.jobs'`

- [ ] **Step 3: Implement `app/jobs.py`**

```python
import asyncio
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable, Optional

from app.extractor import ChannelNotFoundError, extract_channel

JOB_TTL_SECONDS = 60 * 60
SWEEP_INTERVAL_SECONDS = 5 * 60


@dataclass
class JobRecord:
    job_id: str
    channel_url: str
    start_date: Optional[str]
    end_date: Optional[str]
    status: str = "pending"
    processed: int = 0
    total: int = 0
    results: list = field(default_factory=list)
    error_message: Optional[str] = None
    finished_at: Optional[float] = None


class JobStore:
    def __init__(self, extract_fn: Callable = extract_channel):
        self._jobs: dict[str, JobRecord] = {}
        self._queue: "asyncio.Queue[str]" = asyncio.Queue()
        self._extract_fn = extract_fn

    def create_job(
        self, channel_url: str, start_date: Optional[str], end_date: Optional[str]
    ) -> str:
        job_id = uuid.uuid4().hex
        self._jobs[job_id] = JobRecord(
            job_id=job_id,
            channel_url=channel_url,
            start_date=start_date,
            end_date=end_date,
        )
        self._queue.put_nowait(job_id)
        return job_id

    def get(self, job_id: str) -> Optional[JobRecord]:
        return self._jobs.get(job_id)

    async def worker_loop(self) -> None:
        while True:
            job_id = await self._queue.get()
            await self._run_job(job_id)
            self._queue.task_done()

    async def _run_job(self, job_id: str) -> None:
        job = self._jobs.get(job_id)
        if job is None:
            return

        job.status = "running"

        def on_progress(processed: int, total: int) -> None:
            job.processed = processed
            job.total = total

        try:
            job.results = await asyncio.to_thread(
                self._extract_fn, job.channel_url, job.start_date, job.end_date, on_progress
            )
            job.status = "done"
        except ChannelNotFoundError as exc:
            job.status = "error"
            job.error_message = str(exc)
        except Exception as exc:
            job.status = "error"
            job.error_message = f"Falha ao extrair vídeos do canal: {exc}"
        finally:
            job.finished_at = time.time()

    async def sweep_loop(self) -> None:
        while True:
            await asyncio.sleep(SWEEP_INTERVAL_SECONDS)
            self.sweep_expired()

    def sweep_expired(self) -> None:
        now = time.time()
        expired = [
            job_id
            for job_id, job in self._jobs.items()
            if job.finished_at is not None and now - job.finished_at > JOB_TTL_SECONDS
        ]
        for job_id in expired:
            del self._jobs[job_id]


job_store = JobStore()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_jobs.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add app/jobs.py tests/test_jobs.py
git commit -m "feat: add single-worker job queue with TTL-based cleanup"
```

---

### Task 7: FastAPI application and API endpoints

**Files:**
- Create: `app/main.py`
- Test: `tests/test_main.py`

**Interfaces:**
- Consumes: `normalize_channel_url` (Task 2), `job_store`, `JobRecord` (Task 6), `ExtractRequest`, `ExtractResponse`, `JobStatusResponse`, `VideoItem` (Task 1).
- Produces: FastAPI `app` object with routes `POST /api/extract`, `GET /api/status/{job_id}`, `GET /api/results/{job_id}`, `GET /api/export/{job_id}`, `GET /` — consumed by the frontend (Task 8) and by manual smoke testing (Task 9).

- [ ] **Step 1: Write the failing tests**

Create `tests/test_main.py`:

```python
import time

from fastapi.testclient import TestClient

from app.extractor import ChannelNotFoundError
from app.jobs import JobRecord, job_store
from app.main import app


def fake_extract_success(channel_url, start_date, end_date, on_progress):
    on_progress(1, 1)
    return [
        {
            "id": "abc123",
            "title": "Video 1",
            "description": "Descrição de teste",
            "upload_date": "20240115",
            "url": "https://www.youtube.com/watch?v=abc123",
        }
    ]


def _wait_for_status(client, job_id, target_status, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        response = client.get(f"/api/status/{job_id}")
        if response.json()["status"] == target_status:
            return response.json()
        time.sleep(0.1)
    raise AssertionError(f"job {job_id} não chegou a '{target_status}' a tempo")


def test_extract_flow_end_to_end():
    job_store._extract_fn = fake_extract_success
    with TestClient(app) as client:
        response = client.post(
            "/api/extract",
            json={"channel": "@algumcanal", "start_date": None, "end_date": None},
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
    def failing_extract(channel_url, start_date, end_date, on_progress):
        raise ChannelNotFoundError(
            "Canal não encontrado. Verifique o nome/handle e tente novamente."
        )

    job_store._extract_fn = failing_extract
    with TestClient(app) as client:
        response = client.post(
            "/api/extract",
            json={"channel": "@canalinexistente", "start_date": None, "end_date": None},
        )
        job_id = response.json()["job_id"]

        status = _wait_for_status(client, job_id, "error")
        assert "não encontrado" in status["error_message"]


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
        channel_url="https://www.youtube.com/@nome/videos",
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
        channel_url="https://www.youtube.com/@nome/videos",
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


def test_export_invalid_format_returns_422():
    job_store._jobs["done-job-2"] = JobRecord(
        job_id="done-job-2",
        channel_url="https://www.youtube.com/@nome/videos",
        start_date=None,
        end_date=None,
        status="done",
        results=[],
    )
    with TestClient(app) as client:
        response = client.get("/api/export/done-job-2?format=xml")
        assert response.status_code == 422


def test_index_page_served():
    with TestClient(app) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_main.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.main'`

- [ ] **Step 3: Implement `app/main.py`**

```python
import asyncio
import csv
import io
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.extractor import normalize_channel_url
from app.jobs import job_store
from app.models import ExtractRequest, ExtractResponse, JobStatusResponse, VideoItem

STATIC_DIR = Path(__file__).parent / "static"
CSV_FIELDNAMES = ["id", "title", "description", "upload_date", "url"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    worker_task = asyncio.create_task(job_store.worker_loop())
    sweep_task = asyncio.create_task(job_store.sweep_loop())
    yield
    worker_task.cancel()
    sweep_task.cancel()


app = FastAPI(title="YouTube Channel Scraper", lifespan=lifespan)


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.post("/api/extract", response_model=ExtractResponse)
async def extract(request: ExtractRequest) -> ExtractResponse:
    try:
        channel_url = normalize_channel_url(request.channel)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    job_id = job_store.create_job(channel_url, request.start_date, request.end_date)
    return ExtractResponse(job_id=job_id)


@app.get("/api/status/{job_id}", response_model=JobStatusResponse)
async def status(job_id: str) -> JobStatusResponse:
    job = job_store.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job não encontrado ou expirado.")
    return JobStatusResponse(
        status=job.status,
        processed=job.processed,
        total=job.total,
        error_message=job.error_message,
    )


@app.get("/api/results/{job_id}", response_model=list[VideoItem])
async def results(job_id: str) -> list[dict]:
    job = job_store.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job não encontrado ou expirado.")
    if job.status != "done":
        raise HTTPException(
            status_code=409, detail=f"Job ainda não concluído (status: {job.status})."
        )
    return job.results


@app.get("/api/export/{job_id}")
async def export(job_id: str, format: str = "json"):
    job = job_store.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job não encontrado ou expirado.")
    if job.status != "done":
        raise HTTPException(
            status_code=409, detail=f"Job ainda não concluído (status: {job.status})."
        )

    if format == "csv":
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=CSV_FIELDNAMES)
        writer.writeheader()
        writer.writerows(job.results)
        return Response(
            content=buffer.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=videos_{job_id}.csv"},
        )

    if format == "json":
        return JSONResponse(
            content=job.results,
            headers={"Content-Disposition": f"attachment; filename=videos_{job_id}.json"},
        )

    raise HTTPException(status_code=422, detail="Formato inválido. Use 'json' ou 'csv'.")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_main.py -v`
Expected: 9 passed

- [ ] **Step 5: Run the full test suite**

Run: `uv run pytest -v`
Expected: all tests across `test_models.py`, `test_extractor.py`, `test_jobs.py`, `test_main.py` pass.

- [ ] **Step 6: Commit**

```bash
git add app/main.py tests/test_main.py
git commit -m "feat: expose extract/status/results/export API endpoints"
```

---

### Task 8: Frontend (form, polling, results table, export links)

**Files:**
- Create: `app/static/index.html`
- Create: `app/static/app.js`
- Create: `app/static/style.css`

**Interfaces:**
- Consumes: `POST /api/extract`, `GET /api/status/{job_id}`, `GET /api/results/{job_id}`, `GET /api/export/{job_id}` (Task 7).
- Produces: the served UI at `/`; no other task depends on these files' internals.

- [ ] **Step 1: Create `app/static/index.html`**

```html
<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>YouTube Channel Scraper</title>
    <link rel="stylesheet" href="/static/style.css" />
</head>
<body>
    <main class="container">
        <h1>YouTube Channel Scraper</h1>
        <p class="subtitle">Extraia títulos, descrições e datas de vídeos de um canal, sem usar a API oficial.</p>

        <form id="extract-form">
            <label for="channel">Canal (URL, @handle ou nome)</label>
            <input type="text" id="channel" name="channel" placeholder="@nomedocanal" required />

            <fieldset>
                <legend>Período</legend>
                <div class="presets" id="presets">
                    <button type="button" data-preset="7">Última semana</button>
                    <button type="button" data-preset="30">Último mês</button>
                    <button type="button" data-preset="90">Últimos 3 meses</button>
                    <button type="button" data-preset="180">Últimos 6 meses</button>
                    <button type="button" data-preset="year">Este ano</button>
                    <button type="button" data-preset="all" class="active">Todo o período</button>
                    <button type="button" data-preset="custom">Personalizado</button>
                </div>

                <div class="custom-dates" id="custom-dates" hidden>
                    <label for="start-date">Início</label>
                    <input type="date" id="start-date" name="start-date" />
                    <label for="end-date">Fim</label>
                    <input type="date" id="end-date" name="end-date" />
                </div>
            </fieldset>

            <button type="submit" id="submit-button">Buscar vídeos</button>
        </form>

        <section id="error-banner" class="error-banner" hidden></section>

        <section id="progress-section" hidden>
            <p id="progress-text">Processando...</p>
            <progress id="progress-bar" value="0" max="1"></progress>
        </section>

        <section id="results-section" hidden>
            <div class="export-buttons">
                <a id="export-json" href="#" download>Exportar JSON</a>
                <a id="export-csv" href="#" download>Exportar CSV</a>
            </div>
            <p id="empty-message" hidden>Nenhum vídeo encontrado nesse período.</p>
            <table id="results-table">
                <thead>
                    <tr>
                        <th>Título</th>
                        <th>Data</th>
                        <th>Descrição</th>
                        <th>Link</th>
                    </tr>
                </thead>
                <tbody id="results-body"></tbody>
            </table>
        </section>
    </main>

    <script src="/static/app.js"></script>
</body>
</html>
```

- [ ] **Step 2: Create `app/static/app.js`**

```javascript
const form = document.getElementById("extract-form");
const presetsContainer = document.getElementById("presets");
const customDatesContainer = document.getElementById("custom-dates");
const startDateInput = document.getElementById("start-date");
const endDateInput = document.getElementById("end-date");
const submitButton = document.getElementById("submit-button");
const errorBanner = document.getElementById("error-banner");
const progressSection = document.getElementById("progress-section");
const progressText = document.getElementById("progress-text");
const progressBar = document.getElementById("progress-bar");
const resultsSection = document.getElementById("results-section");
const resultsBody = document.getElementById("results-body");
const emptyMessage = document.getElementById("empty-message");
const exportJsonLink = document.getElementById("export-json");
const exportCsvLink = document.getElementById("export-csv");

let selectedPreset = "all";
let pollTimer = null;

function formatDate(date) {
    return date.toISOString().slice(0, 10);
}

function computePresetRange(preset) {
    const today = new Date();
    if (preset === "all") {
        return { start: null, end: null };
    }
    if (preset === "year") {
        return { start: `${today.getFullYear()}-01-01`, end: formatDate(today) };
    }
    const days = parseInt(preset, 10);
    const start = new Date(today);
    start.setDate(start.getDate() - days);
    return { start: formatDate(start), end: formatDate(today) };
}

presetsContainer.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-preset]");
    if (!button) return;

    presetsContainer.querySelectorAll("button").forEach((b) => b.classList.remove("active"));
    button.classList.add("active");
    selectedPreset = button.dataset.preset;
    customDatesContainer.hidden = selectedPreset !== "custom";
});

function hideError() {
    errorBanner.hidden = true;
    errorBanner.textContent = "";
}

function showError(message) {
    errorBanner.hidden = false;
    errorBanner.textContent = message;
}

function truncate(text, maxLength) {
    if (!text || text.length <= maxLength) {
        return { short: text || "", isTruncated: false };
    }
    return { short: text.slice(0, maxLength) + "...", isTruncated: true };
}

function formatUploadDate(uploadDate) {
    if (!uploadDate || uploadDate.length !== 8) return uploadDate || "";
    return `${uploadDate.slice(0, 4)}-${uploadDate.slice(4, 6)}-${uploadDate.slice(6, 8)}`;
}

function buildDescriptionCell(description) {
    const cell = document.createElement("td");
    const { short, isTruncated } = truncate(description, 150);

    const textSpan = document.createElement("span");
    textSpan.textContent = short;
    cell.appendChild(textSpan);

    if (isTruncated) {
        let expanded = false;
        const toggle = document.createElement("button");
        toggle.type = "button";
        toggle.className = "toggle-description";
        toggle.textContent = "ver mais";
        toggle.addEventListener("click", () => {
            expanded = !expanded;
            textSpan.textContent = expanded ? description : short;
            toggle.textContent = expanded ? "ver menos" : "ver mais";
        });
        cell.appendChild(document.createTextNode(" "));
        cell.appendChild(toggle);
    }

    return cell;
}

function renderResults(videos) {
    resultsBody.innerHTML = "";
    emptyMessage.hidden = videos.length !== 0;

    videos.forEach((video) => {
        const row = document.createElement("tr");

        const titleCell = document.createElement("td");
        titleCell.textContent = video.title;

        const dateCell = document.createElement("td");
        dateCell.textContent = formatUploadDate(video.upload_date);

        const descCell = buildDescriptionCell(video.description);

        const linkCell = document.createElement("td");
        const link = document.createElement("a");
        link.href = video.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = "Assistir";
        linkCell.appendChild(link);

        row.append(titleCell, dateCell, descCell, linkCell);
        resultsBody.appendChild(row);
    });
}

async function pollStatus(jobId) {
    try {
        const response = await fetch(`/api/status/${jobId}`);
        if (!response.ok) {
            const body = await response.json().catch(() => ({}));
            throw new Error(body.detail || "Falha ao consultar status do job.");
        }
        const data = await response.json();

        progressText.textContent = `${data.processed} de ${data.total || "?"} vídeos processados`;
        progressBar.max = data.total || 1;
        progressBar.value = data.processed;

        if (data.status === "done") {
            clearInterval(pollTimer);
            await loadResults(jobId);
        } else if (data.status === "error") {
            clearInterval(pollTimer);
            progressSection.hidden = true;
            showError(data.error_message || "Falha ao processar o canal.");
            submitButton.disabled = false;
        }
    } catch (err) {
        clearInterval(pollTimer);
        progressSection.hidden = true;
        showError(err.message);
        submitButton.disabled = false;
    }
}

async function loadResults(jobId) {
    try {
        const response = await fetch(`/api/results/${jobId}`);
        if (!response.ok) {
            const body = await response.json().catch(() => ({}));
            throw new Error(body.detail || "Falha ao carregar resultados.");
        }
        const videos = await response.json();

        progressSection.hidden = true;
        resultsSection.hidden = false;
        exportJsonLink.href = `/api/export/${jobId}?format=json`;
        exportCsvLink.href = `/api/export/${jobId}?format=csv`;
        renderResults(videos);
    } catch (err) {
        showError(err.message);
    } finally {
        submitButton.disabled = false;
    }
}

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    hideError();
    resultsSection.hidden = true;
    submitButton.disabled = true;

    const channel = document.getElementById("channel").value.trim();
    let startDate = null;
    let endDate = null;

    if (selectedPreset === "custom") {
        startDate = startDateInput.value || null;
        endDate = endDateInput.value || null;
    } else {
        const range = computePresetRange(selectedPreset);
        startDate = range.start;
        endDate = range.end;
    }

    try {
        const response = await fetch("/api/extract", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ channel, start_date: startDate, end_date: endDate }),
        });

        if (!response.ok) {
            const body = await response.json().catch(() => ({}));
            throw new Error(body.detail || "Falha ao iniciar a extração.");
        }

        const { job_id: jobId } = await response.json();

        progressSection.hidden = false;
        progressText.textContent = "Iniciando...";
        progressBar.value = 0;

        pollTimer = setInterval(() => pollStatus(jobId), 1500);
    } catch (err) {
        showError(err.message);
        submitButton.disabled = false;
    }
});
```

- [ ] **Step 3: Create `app/static/style.css`**

```css
:root {
    color-scheme: light dark;
    --accent: #cc0000;
    --bg: #ffffff;
    --fg: #1a1a1a;
    --border: #d0d0d0;
}

@media (prefers-color-scheme: dark) {
    :root {
        --bg: #121212;
        --fg: #f0f0f0;
        --border: #3a3a3a;
    }
}

* {
    box-sizing: border-box;
}

body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: var(--bg);
    color: var(--fg);
}

.container {
    max-width: 900px;
    margin: 0 auto;
    padding: 2rem 1rem;
}

h1 {
    margin-bottom: 0.25rem;
}

.subtitle {
    color: #888;
    margin-top: 0;
}

form {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    margin-bottom: 1.5rem;
}

input[type="text"],
input[type="date"] {
    padding: 0.5rem;
    border: 1px solid var(--border);
    border-radius: 4px;
    background: transparent;
    color: var(--fg);
}

fieldset {
    border: 1px solid var(--border);
    border-radius: 6px;
}

.presets {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
}

.presets button {
    padding: 0.4rem 0.75rem;
    border: 1px solid var(--border);
    border-radius: 999px;
    background: transparent;
    color: var(--fg);
    cursor: pointer;
}

.presets button.active {
    background: var(--accent);
    color: white;
    border-color: var(--accent);
}

.custom-dates {
    display: flex;
    gap: 0.5rem;
    align-items: center;
    margin-top: 0.75rem;
    flex-wrap: wrap;
}

button[type="submit"] {
    padding: 0.6rem 1rem;
    border: none;
    border-radius: 4px;
    background: var(--accent);
    color: white;
    cursor: pointer;
    align-self: flex-start;
}

button[type="submit"]:disabled {
    opacity: 0.6;
    cursor: not-allowed;
}

.error-banner {
    background: #fdecea;
    color: #611a15;
    border: 1px solid #f5c6cb;
    padding: 0.75rem 1rem;
    border-radius: 4px;
    margin-bottom: 1rem;
}

@media (prefers-color-scheme: dark) {
    .error-banner {
        background: #3a1f1f;
        color: #ffb4b4;
        border-color: #612626;
    }
}

#progress-section {
    margin-bottom: 1.5rem;
}

progress {
    width: 100%;
}

.export-buttons {
    display: flex;
    gap: 1rem;
    margin-bottom: 1rem;
}

.export-buttons a {
    padding: 0.4rem 0.9rem;
    border: 1px solid var(--border);
    border-radius: 4px;
    text-decoration: none;
    color: var(--fg);
}

table {
    width: 100%;
    border-collapse: collapse;
}

th, td {
    text-align: left;
    padding: 0.5rem;
    border-bottom: 1px solid var(--border);
    vertical-align: top;
}

.toggle-description {
    background: none;
    border: none;
    color: var(--accent);
    cursor: pointer;
    padding: 0;
    font-size: 0.9em;
}
```

- [ ] **Step 4: Verify the server serves the frontend correctly**

Run: `uv run uvicorn app.main:app --port 8000 &` then, after a second, run:
```bash
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/static/app.js
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/static/style.css
```
Expected: all three print `200`. Then stop the server: `kill %1`.

- [ ] **Step 5: Commit**

```bash
git add app/static/index.html app/static/app.js app/static/style.css
git commit -m "feat: add vanilla HTML/CSS/JS frontend for extraction and results"
```

---

### Task 9: README and end-to-end manual verification

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: everything from Tasks 1–8.
- Produces: no new code interfaces — this is documentation plus a final manual smoke test.

- [ ] **Step 1: Write `README.md`**

```markdown
# YouTube Channel Scraper

Aplicação web para extrair títulos, descrições e datas de publicação de vídeos
de um canal do YouTube dentro de um período escolhido, usando `yt-dlp` (sem
depender da YouTube Data API oficial).

## Requisitos

- Python 3.12+

## Instalação

Com `uv` (recomendado, já usado neste projeto):

\`\`\`bash
uv sync
\`\`\`

Ou com pip puro:

\`\`\`bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
\`\`\`

## Executando

\`\`\`bash
uvicorn app.main:app --reload
\`\`\`

Acesse http://127.0.0.1:8000 no navegador.

## Uso

1. Informe o canal (URL completa, `@handle` ou nome sem `@`).
2. Escolha um atalho de período ou "Personalizado" com datas específicas.
3. Clique em "Buscar vídeos" e acompanhe o progresso.
4. Ao concluir, veja a lista de vídeos e exporte em JSON ou CSV.

## Rodando os testes

\`\`\`bash
uv run pytest
\`\`\`

## Limitações conhecidas

- Resultados ficam apenas em memória e expiram 1 hora após a conclusão do job.
- Apenas uma extração roda por vez (fila FIFO) para reduzir risco de
  rate-limiting do YouTube.
- Não baixa vídeos — apenas metadados (título, descrição, data, URL).
```

- [ ] **Step 2: Run the full automated test suite one last time**

Run: `uv run pytest -v`
Expected: all tests pass (36 tests across the four test files).

- [ ] **Step 3: Manual end-to-end smoke test (requires network access to YouTube)**

Run: `uv run uvicorn app.main:app --reload` and in a browser open `http://127.0.0.1:8000`.
- Enter a real, small, public channel handle (e.g. `@nomedeumcanalreal`), pick "Último mês", click "Buscar vídeos".
- Confirm the progress counter updates, then a results table appears (or the "nenhum vídeo encontrado" message if the channel had no uploads that month).
- Click "Exportar JSON" and "Exportar CSV" and confirm both download a valid file with the expected videos.
- Enter an obviously invalid channel (e.g. `@este-canal-nao-existe-123456789`) and confirm a friendly error banner appears instead of a blank page or unhandled 500.

- [ ] **Step 4: Commit**

```bash
git add README.md
git commit -m "docs: add setup and usage instructions"
```

---

## Plan Self-Review Notes

- **Spec coverage:** channel normalization (Task 2), background extraction (Tasks 5–6), single-job queue (Task 6), status/results/export endpoints (Task 7), presets + custom dates + polling + truncated descriptions + export buttons (Task 8), friendly error handling for invalid channel / empty period (Tasks 3, 6, 7, 8), retry with backoff (Task 4), TTL-based in-memory expiration (Task 6), `requirements.txt` + `README.md` (Tasks 1, 9) — all covered.
- **Type consistency checked:** `VideoItem`/`JobStatusResponse` fields (Task 1) match the dict keys produced by `extract_channel`/`get_video_details` (Tasks 4–5) and consumed in `app/main.py` (Task 7) and `app.js` (Task 8): `id`, `title`, `description`, `upload_date`, `url`.
- **Out of scope confirmed absent:** no auth, no database, no video download, no SSE — matches the approved design.
