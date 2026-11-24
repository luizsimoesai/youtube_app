# YouTube Channel Scraper — Web App

Date: 2026-07-21
Status: Approved

## Goal

Build a Python web application that extracts the title, description and
publication date of the videos of a YouTube channel within a period chosen by
the user, without using the official YouTube Data API — using `yt-dlp`, with
the same logic as the reference script `youtube_channel_scraper.py`, adapted to
run as a web backend with FastAPI + a simple static frontend.

## Scope

**In scope:**
- Web form to enter the channel (full URL, `@handle`, or handle without `@`)
  and the period (quick shortcuts or custom dates).
- Background extraction, with progress available through polling.
- Results displayed in a table, with a truncated/expandable description.
- Export of the results as JSON and CSV.
- Friendly handling of an invalid channel, a channel with no videos in the
  period, and YouTube rate limiting (simple retry).

**Out of scope (explicit in the original request):**
- User authentication.
- Persistent database (results only in memory, with time-based expiration).
- Downloading the videos themselves (metadata only).

## Architecture

### Project structure

```
app/
  main.py          # FastAPI app, routes, serves static/ and the initial template
  extractor.py     # scraping logic based on the reference script
  jobs.py          # in-memory job store, execution queue, TTL sweep
  models.py        # Pydantic schemas (request/response)
  static/
    index.html
    app.js
    style.css
requirements.txt    # dependencies for plain pip usage
README.md           # install/run instructions
```

The existing `pyproject.toml` (created via `uv init`) is updated with the real
project dependencies (fastapi, uvicorn, yt-dlp, jinja2, python-multipart if
needed). The root `main.py` is no longer used — the entrypoint becomes
`app/main.py`, run via `uvicorn app.main:app --reload`. `requirements.txt` is
generated/maintained in parallel for those who prefer plain pip, without uv.

### Channel normalization

Given the user's input (full URL, `@handle`, or a name without `@`), the
normalization function in `extractor.py` always produces a URL for the
`/videos` tab:
- If it is already a `youtube.com/...` URL: ensures it ends in `/videos` (adds
  it if missing, replaces suffixes such as `/streams`, `/shorts` with `/videos`).
- If it starts with `@`: builds `https://www.youtube.com/@handle/videos`.
- If it is just a name without `@`: assumes it is a handle and builds
  `https://www.youtube.com/@name/videos`.

### Job queue and background execution

- A single async worker (task created on FastAPI startup) consumes an
  `asyncio.Queue` of jobs. Only **one job runs at a time** (explicit decision,
  to reduce the risk of YouTube rate limiting); extra jobs wait in the queue
  with status `pending`.
- `POST /api/extract` creates the job record (status `pending`), enqueues it
  and returns the `job_id` immediately — it does not block the request.
- The worker processes jobs in FIFO order, updating the record to `running`
  when it starts.
- All `yt-dlp` calls (blocking by nature) run via `asyncio.to_thread(...)`
  inside the worker, so they never freeze the event loop or the
  status/polling routes during extraction.

### Extraction logic (`extractor.py`)

Based directly on the reference script:
1. `get_channel_video_ids(channel_url)`: fast listing via
   `extract_flat="in_playlist"` — returns all video IDs of the channel (and the
   total, used as the "estimated total" in the progress). Errors here (channel
   not found, no entries) result in an `error` job with a friendly message.
2. For each video, in the order returned by YouTube (reverse chronological):
   - `get_video_details(video_id)`: extracts title, description, `upload_date`.
   - **Safe optimization:** since the listing comes from newest to oldest, upon
     finding the first video with `upload_date < start_date`, the loop stops
     processing the remaining videos (they will all be even older). This does
     not compromise correctness — no video inside the period is skipped, only
     the old tail is cut early.
   - Videos with `upload_date > end_date` are skipped (but the loop continues,
     since there may be pinned videos out of order at the top).
   - Videos inside the period are accumulated in the result.
   - Progress (`processed`/`total`) is updated after each processed video.
3. **Retry:** each `get_video_details` call tries up to 2 times (1 retry)
   with a 2s backoff on `yt-dlp` exceptions (timeouts, network errors,
   possible rate limiting). If both attempts fail, that specific video is
   skipped (internal log) and the extraction continues — it does not bring
   down the whole job.

### Job store and expiration

- In-memory dict: `job_id -> JobRecord` (status, processed, total, results,
  error_message, created_at, finished_at).
- Possible statuses: `pending`, `running`, `done`, `error`.
- TTL of **1 hour from completion** (`done` or `error`). A periodic task (every
  few minutes) walks the dict and removes expired jobs. Jobs in
  `pending`/`running` never expire mid-execution.
- Accessing a `job_id` that expired or never existed returns 404 with a clear
  message ("job not found or expired").

### API

- `POST /api/extract`
  - Request: `{ channel: str, start_date: str | null, end_date: str | null, preset: str | null }`
    (the frontend translates the quick shortcuts — "last week", "last month",
    etc. — into absolute `start_date`/`end_date` before sending; "all time"
    sends both as `null`.)
  - Response: `{ job_id: str }` (immediate, non-blocking).
- `GET /api/status/{job_id}`
  - Response: `{ status, processed, total, error_message }`.
- `GET /api/results/{job_id}`
  - Response: list of already filtered videos: `{ id, title, description, upload_date, url }[]`.
  - If `status != done`, returns 409 with a message saying the job has not
    finished yet.
- `GET /api/export/{job_id}?format=json|csv`
  - Returns a file for download (`Content-Disposition: attachment`).
  - 409 if the job is not `done`; 404 if it does not exist/expired.

### Frontend

- `index.html` (served via Jinja2 or plain static) with:
  - Text field for the channel.
  - Quick shortcuts (buttons): Last week, Last month, Last 3 months,
    Last 6 months, This year, All time.
  - "Custom" toggle that enables two `<input type="date">`.
  - "Fetch videos" button.
- `app.js`:
  - Computes absolute dates for the quick shortcuts on the client side.
  - `POST /api/extract`, receives `job_id`.
  - Polls `GET /api/status/{job_id}` every ~1.5s, updating a bar/counter
    "X of Y videos processed".
  - On `status == done`, fetches `GET /api/results/{job_id}` and renders the
    table (Title, Date, truncated Description with a client-side
    "show more"/"show less" toggle, Link).
  - "Export JSON"/"Export CSV" buttons point to
    `/api/export/{job_id}?format=...` as a direct download link.
  - On `status == error`, or on network/HTTP failures, shows an error banner
    with the friendly message (no blank screen).
- `style.css`: simple styling, no framework.

## Error handling

- Invalid/nonexistent channel: the `yt-dlp` error in the initial listing is
  caught, and the job goes to `error` with a message like "Channel not found.
  Check the name/handle and try again."
- No videos in the period: the job finishes `done` with an empty list; the
  frontend shows the message "No videos found in this period." instead of an
  empty table.
- YouTube rate limiting: retry (2 attempts, 2s backoff) per video; if it
  persists globally (e.g. the initial listing fails due to rate limiting), a
  clear message suggests trying again later.
- No unhandled exception should reach a generic 500 in the routes — specific
  handlers translate expected errors into JSON responses with a message and
  an appropriate HTTP status (404/409/422).

## Out of scope / not implemented now

- User authentication.
- Persistent database.
- Downloading the videos (metadata only: title, description, date, URL).
- Concurrency of multiple simultaneous jobs (serialized queue, 1 at a time).
- Server-Sent Events (polling chosen for simplicity).
