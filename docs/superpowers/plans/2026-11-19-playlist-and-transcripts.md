# Playlists, Single Videos and Transcripts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The app accepts a channel, playlist or single video, optionally extracts the transcript (original language, no timestamps), writes an organized folder in `outputs/`, and gets a light look with blues, grays and red highlights.

**Architecture:** `extractor.py` classifies the input and extracts videos (with transcripts via `yt-dlp` subtitles); a new `exports.py` module centralizes CSV/JSON (today in `main.py`) and `output.py` writes the folder; `jobs.py` orchestrates and `main.py` exposes everything in the API. The frontend stays static (plain HTML/CSS/JS).

**Tech Stack:** Python 3.12, FastAPI, yt-dlp, pytest (with `unittest.mock` for `yt_dlp.YoutubeDL`), HTML/CSS/JS without a framework.

**Spec:** `docs/superpowers/specs/2026-11-19-playlist-and-transcripts-design.md`

## Global Constraints

- No Google API, no key, no cost: only `yt-dlp`.
- YouTube host validation (`ALLOWED_YOUTUBE_HOSTS`) and CSV formula neutralization (`=`, `+`, `-`, `@`) still apply, including to `transcript`.
- Transcript off (`include_transcript=False`, the default): no folder created, CSV with the same columns as today.
- Transcript: running text without timestamps; the video's original language, manual subtitle before automatic; never translate.
- Period filter: channel keeps the `break` at the first older video; playlist uses `continue`; single video ignores the filter.
- Output folder: `outputs/<source>_<YYYY-MM-DD>/` (collision → suffix `-2`, `-3`), root via env `OUTPUTS_DIR`; names only `[a-z0-9-]`.
- One job at a time (FIFO queue); in-memory results expire in 1 h.
- The request field remains `channel` (compatibility), plus `include_transcript: bool = False`.
- Frontend: light tones, grays and blues, YouTube red highlight (`#cc0000` is already the current `--accent`). Light theme only (decision: remove `prefers-color-scheme: dark`).
- Interface text in English.

## Review Focus

- URL with `v=` **and** `list=` → treated as a video (Task 1).
- Playlist with private/removed items (`None` entries in the flat listing) → skipped without breaking the job (Task 2).
- Nonexistent subtitle, subtitle URL that fails, or a response that is not JSON → video `unavailable`, job continues (Task 3).
- Transcript starting with `=`/`+`/`-`/`@` in the CSV → neutralized (Task 5).
- Titles with `/`, `..`, emoji, empty, very long or repeated → safe and unique file names, nothing written outside the folder (Task 6).

---

### Task 1: Classify the input (channel / playlist / video)

**Files:**
- Modify: `app/extractor.py`
- Test: `tests/test_extractor.py`

**Interfaces:**
- Produces: `classify_source(raw: str) -> tuple[str, str]` returning `(kind, url)` with `kind` in `"channel" | "playlist" | "video"`. For a channel, `url` is exactly what `normalize_channel_url(raw)` returns (existing function, kept).

- [ ] **Step 1: Write the failing tests** (`test_classify_*`):
  - `https://www.youtube.com/playlist?list=PL123` → `("playlist", same URL)`
  - `https://www.youtube.com/watch?v=abc123`, `https://youtu.be/abc123` and `https://www.youtube.com/shorts/abc123` → `kind == "video"`
  - `https://www.youtube.com/watch?v=abc123&list=PL123` → `kind == "video"` (Review Focus)
  - `@channel`, `channel`, `https://www.youtube.com/@channel/videos` → `kind == "channel"`, url equal to `normalize_channel_url`
  - `https://evil.com/playlist?list=PL1` and an empty string → `ValueError`
- [ ] **Step 2: Run** `uv run pytest tests/test_extractor.py -k classify -v` → FAIL (`classify_source` does not exist).
- [ ] **Step 3: Implement `classify_source`** in `app/extractor.py`; reuse the host check from `normalize_channel_url` (extract a private helper to avoid duplication).
- [ ] **Step 4: Run** `uv run pytest tests/test_extractor.py -v` → PASS (including the old `normalize_channel_url` tests).
- [ ] **Step 5: Commit** `feat: classify channel, playlist and video inputs`

### Task 2: List the source's videos, with title

**Files:**
- Modify: `app/extractor.py`
- Test: `tests/test_extractor.py`

**Interfaces:**
- Consumes: `classify_source` (Task 1).
- Produces: `list_source_videos(url: str, kind: str) -> tuple[str, list[str]]` → `(source_title, video_ids)`. Raises `ChannelNotFoundError` if inaccessible or without videos. For `kind == "video"` returns `(video title, [id])` without calling the flat listing. The existing `get_channel_video_ids` keeps working (it can become a wrapper).

- [ ] **Step 1: Write the failing tests** (mock `yt_dlp.YoutubeDL`, like the current tests):
  - `test_list_source_videos_playlist_returns_title_and_ids`: info `{"title": "My List", "entries": [{"id": "a"}, {"id": "b"}]}` → `("My List", ["a", "b"])`
  - `test_list_source_videos_playlist_skips_none_entries`: entries `[None, {"id": "a"}, None]` → ids `["a"]` (Review Focus)
  - `test_list_source_videos_channel_uses_uploader_as_title` (fields `channel`/`uploader`/`title`, in that order)
  - `test_list_source_videos_video_kind_returns_single_id` (id extracted from the `watch?v=`/`youtu.be/`/`shorts/` URL)
  - `test_list_source_videos_empty_raises_channel_not_found`
- [ ] **Step 2: Run** `-k list_source` → FAIL.
- [ ] **Step 3: Implement** reusing the flattening logic from `get_channel_video_ids`.
- [ ] **Step 4: Run** `uv run pytest tests/test_extractor.py -v` → PASS.
- [ ] **Step 5: Commit** `feat: list videos and title for channel, playlist and video`

### Task 3: Transcript of a video

**Files:**
- Modify: `app/extractor.py` (`_get_video_details_once`, `get_video_details`)
- Test: `tests/test_extractor.py`

**Interfaces:**
- Produces:
  - `pick_subtitle_track(info: dict) -> Optional[tuple[str, str]]` → `(language, json3_url)`. Original language = `info["language"]` or the `automatic_captions` key ending in `-orig` (without the suffix). Prefers `subtitles[lang]` (also `lang-XX` with the same prefix); otherwise `automatic_captions["<lang>-orig"]`, otherwise `["<lang>"]`. Only entries with `ext == "json3"`. No language or no track → `None`.
  - `json3_to_text(data: dict) -> str`: concatenates `segs[].utf8` of `events`, normalizes spaces/line breaks, no timestamps.
  - `fetch_transcript(ydl, info: dict) -> tuple[Optional[str], Optional[str]]` → `(text, language)`; any exception, non-JSON response or empty text → `(None, None)`. Downloads with `ydl.urlopen(url)`.
  - `get_video_details(video_id, retries=1, backoff_seconds=2.0, include_transcript=False)`: with `True`, the dict gains `transcript`, `transcript_language`, `transcript_status` (`"ok"` | `"unavailable"`). With `False`, the dict is identical to today's.

- [ ] **Step 1: Write the failing tests:**
  - `test_pick_subtitle_track_prefers_manual_over_automatic` (English; manual `en`, auto `en-orig` → returns the manual one)
  - `test_pick_subtitle_track_falls_back_to_automatic_orig`
  - `test_pick_subtitle_track_keeps_original_language_not_translation` (video in `pt`, existing auto-translated `en` subtitle → returns `pt`)
  - `test_pick_subtitle_track_none_when_no_tracks`
  - `test_json3_to_text_joins_segments_without_timestamps` (events with `segs` and `\n`, result `"Hello world. Second line."`)
  - `test_fetch_transcript_returns_none_on_error_or_invalid_json` (Review Focus: `urlopen` raising an exception; body `b"<html>"`)
  - `test_get_video_details_with_transcript_marks_ok` and `..._unavailable` (no subtitle → `transcript is None`, status `unavailable`, video kept)
  - `test_get_video_details_without_transcript_has_no_transcript_keys`
- [ ] **Step 2: Run** `-k "subtitle or json3 or transcript"` → FAIL.
- [ ] **Step 3: Implement** the four items above. A transcript failure does not trigger the `get_video_details` retry (it is handled inside `fetch_transcript`).
- [ ] **Step 4: Run** `uv run pytest tests/test_extractor.py -v` → PASS.
- [ ] **Step 5: Commit** `feat: extract original-language transcripts via yt-dlp subtitles`

### Task 4: Orchestration per source kind

**Files:**
- Modify: `app/extractor.py`, `app/jobs.py` (only the fakes/signature of `_extract_fn` when needed in this task), `tests/test_jobs.py`, `tests/test_main.py` (update extraction fakes)
- Test: `tests/test_extractor.py`

**Interfaces:**
- Consumes: `list_source_videos`, `get_video_details(..., include_transcript)`.
- Produces: `@dataclass ExtractionResult(source_title: str, videos: list[dict])` and `extract_source(url: str, kind: str, start_date: Optional[str], end_date: Optional[str], include_transcript: bool, on_progress: Optional[Callable[[int, int], None]] = None) -> ExtractionResult`. `extract_channel` is removed (migrate its tests to `extract_source(kind="channel")`).

- [ ] **Step 1: Write the failing tests** (mock `list_source_videos` and `get_video_details`):
  - The current `extract_channel` tests ported to `kind="channel"`: they keep the `break` at the first old video.
  - `test_extract_source_playlist_does_not_break_on_older_video`: order `[2024-03, 2023-01, 2024-02]`, start `2024-01-01` → result contains 2024-03 and 2024-02.
  - `test_extract_source_video_ignores_date_range`: a 2020 video with a 2024 period → returned.
  - `test_extract_source_passes_include_transcript_through`.
  - `test_extract_source_returns_source_title`.
- [ ] **Step 2: Run** `uv run pytest tests/test_extractor.py -k extract_source -v` → FAIL.
- [ ] **Step 3: Implement `extract_source`**; update the `_extract_fn` fakes in `tests/test_jobs.py`/`tests/test_main.py` to the new signature and `ExtractionResult` return; adjust `JobStore._run_job` just enough to call the new function and store `result.videos` in `job.results` and `result.source_title` in `job.source_title` (new `JobRecord` fields: `kind`, `include_transcript`, `source_title`). `create_job(source_url, kind, start_date, end_date, include_transcript=False) -> str`.
- [ ] **Step 4: Run** `uv run pytest -v` → everything PASS.
- [ ] **Step 5: Commit** `feat: extract_source with per-kind date filtering`

### Task 5: Export module (JSON/CSV) with transcript

**Files:**
- Create: `app/exports.py`
- Modify: `app/main.py` (starts using `exports`), `app/models.py`
- Test: `tests/test_exports.py`, `tests/test_models.py`, `tests/test_main.py`

**Interfaces:**
- Produces: `build_csv(rows: list[dict], include_transcript: bool) -> str` (columns `id,title,description,upload_date,url` + `transcript_language,transcript_status,transcript` when `include_transcript`; neutralizes `title`, `description` and `transcript` starting with `=`, `+`, `-`, `@`); `sanitize_csv_field(value: str) -> str` (moved from `main.py`).
- `VideoItem` gains `transcript: Optional[str] = None`, `transcript_language: Optional[str] = None`, `transcript_status: Optional[str] = None`. `ExtractRequest` gains `include_transcript: bool = False`. `JobStatusResponse` gains `output_dir: Optional[str] = None` and `source_kind: Optional[str] = None`.

- [ ] **Step 1: Write the failing tests:**
  - `test_build_csv_without_transcript_has_original_columns` (header identical to the current one)
  - `test_build_csv_with_transcript_adds_columns`
  - `test_build_csv_neutralizes_formula_in_transcript` (`"=HYPERLINK(...)"` → starts with `'`) (Review Focus)
  - Models: `VideoItem` accepts an old item without the new fields; `ExtractRequest` default `include_transcript is False`.
  - The existing `/api/export/{id}?format=csv` test keeps passing.
- [ ] **Step 2: Run** `uv run pytest tests/test_exports.py -v` → FAIL.
- [ ] **Step 3: Implement** moving the CSV logic from `main.py` to `exports.py` (without duplicating); `main.py` decides `include_transcript` from the job.
- [ ] **Step 4: Run** `uv run pytest -v` → PASS.
- [ ] **Step 5: Commit** `refactor: move CSV export to exports module and support transcripts`

### Task 6: Write the output folder

**Files:**
- Create: `app/output.py`
- Test: `tests/test_output.py`

**Interfaces:**
- Consumes: `build_csv` (Task 5).
- Produces:
  - `slugify(text: str, max_len: int = 60) -> str` — only `[a-z0-9-]`, strips accents, never empty (fallback `"untitled"`).
  - `write_output_folder(root: Path, source_title: str, videos: list[dict], today: date) -> Path` — creates `root/<slug>_<YYYY-MM-DD>/` (suffix `-2`, `-3` on collision) with `index.md`, `videos.json`, `videos.csv` and `<upload_date YYYY-MM-DD>_<title-slug>_<id>.md` per video (title, date, URL, language, description, transcript or the notice "no transcript available"). Returns the created folder.
  - `get_outputs_root() -> Path` — `OUTPUTS_DIR` if defined, otherwise `outputs/` at the project root.

- [ ] **Step 1: Write the failing tests** (use `tmp_path`):
  - `test_slugify_strips_accents_and_symbols`, `test_slugify_blocks_path_traversal` (`"../../etc/passwd"` → no `/` or `.`), `test_slugify_empty_and_emoji_only_fallback`, `test_slugify_truncates`
  - `test_write_output_folder_creates_expected_files` (names, `index.md` links each `.md`, valid `videos.json`)
  - `test_write_output_folder_collision_adds_suffix`
  - `test_write_output_folder_same_title_two_videos_distinct_files` (same date and title, different ids → 2 files)
  - `test_write_output_folder_never_writes_outside_root` (hostile title; all resolved paths inside the folder)
  - `test_get_outputs_root_respects_env` (`monkeypatch.setenv`)
- [ ] **Step 2: Run** `uv run pytest tests/test_output.py -v` → FAIL.
- [ ] **Step 3: Implement** in `app/output.py`; the exact format of the `.md` is up to the implementer, as long as it contains the fields above.
- [ ] **Step 4: Run** `uv run pytest tests/test_output.py -v` → PASS.
- [ ] **Step 5: Commit** `feat: write organized output folder for transcripts`

### Task 7: Wire everything into the job and the API

**Files:**
- Modify: `app/jobs.py`, `app/main.py`, `.gitignore`
- Test: `tests/test_jobs.py`, `tests/test_main.py`

**Interfaces:**
- Consumes: `classify_source`, `extract_source`, `write_output_folder`, `get_outputs_root`.
- Produces: `POST /api/extract` uses `classify_source` (422 on `ValueError`) and passes `kind` and `include_transcript` to `create_job`; `JobRecord.output_dir: Optional[str]`; `GET /api/status/{id}` returns `output_dir` and `source_kind`; `/api/results` returns the transcript fields; CSV export uses `build_csv(rows, job.include_transcript)`.

- [ ] **Step 1: Write the failing tests** (with a fake `job_store._extract_fn`):
  - `test_extract_playlist_url_is_accepted_and_kind_is_playlist`
  - `test_extract_with_transcript_writes_folder_and_exposes_output_dir` (`OUTPUTS_DIR` → `tmp_path`; the final status has an existing `output_dir`)
  - `test_extract_without_transcript_creates_no_folder` (anti-goal)
  - `test_folder_write_failure_sets_error_but_keeps_results` (monkeypatch of `write_output_folder` raising `OSError`: see note below)
  - `test_extract_rejects_non_youtube_playlist_host_422`
- [ ] **Step 2: Run** `uv run pytest tests/test_main.py tests/test_jobs.py -v` → FAIL.
- [ ] **Step 3: Implement** the folder writing in `_run_job` via `asyncio.to_thread`, only when `include_transcript`; `outputs/` in `.gitignore`. Note: the spec asks for "in-memory results remain accessible" even when writing fails — since `/api/results` requires `status == "done"`, a write failure must keep `status="done"` and fill `error_message` with the warning (plan decision; the test above checks `status == "done"`, `output_dir is None` and a non-empty `error_message`).
- [ ] **Step 4: Run** `uv run pytest -v` → PASS.
- [ ] **Step 5: Commit** `feat: wire playlist, video and transcript options through job and API`

### Task 8: Frontend — functionality

**Files:**
- Modify: `app/static/index.html`, `app/static/app.js`

**Interfaces:**
- Consumes: `include_transcript` in the request; `output_dir`, `source_kind` in the status; `transcript*` in the results.

- [ ] **Step 1: Implement** in the HTML: label "Channel, playlist or video (URL, @handle or name)"; checkbox `#include-transcript` "Include transcript"; updated title/subtitle; "Transcript" column in the table; `#output-dir` element for the folder path; `#video-note` notice ("For a single video, the period is ignored").
- [ ] **Step 2: Implement** in the JS: send `include_transcript`; read `source_kind` from the status and show/hide the notice and the period fieldset according to the kind; transcript column with status ("Available"/"No transcript") and a preview with "show more" (reuse `buildDescriptionCell`, generalizing it); show `output_dir` on completion; error/warning messages (`error_message` with a `done` job) shown without hiding the results. Use `textContent` (never `innerHTML`) for all text coming from YouTube.
- [ ] **Step 3: Verify manually** with the `run` skill: start `uv run uvicorn app.main:app`, paste a short playlist with "Include transcript" checked; expected: progress, table with transcript column, folder path, and the folder created with the files. Repeat with a single video and with an `@channel` without a transcript (no new folder, table without the transcript column filled).
- [ ] **Step 4: Commit** `feat: frontend support for playlists, videos and transcripts`

### Task 9: Frontend — visual redesign

**Files:**
- Modify: `app/static/style.css`, `app/static/index.html` (only supporting classes/structure)

- [ ] **Step 1: Implement** with the `frontend-design:frontend-design` skill: CSS variables at the root — very light blue-gray background, white card, gray borders and secondary text, blue for focus/links/active states, red `#cc0000` for the primary button, title/icon highlight and progress bar; remove the `prefers-color-scheme: dark` block; `color-scheme: light`. Update: header, form as a card, period buttons (active in blue), checkbox, table (gray header, rows with light blue hover), export links, error banner (soft red) and notice. Responsive down to ~360 px; visible focus and legible contrast (text ≥ 4.5:1).
- [ ] **Step 2: Verify visually** in the browser (`run` skill): empty, progress, results, error states, and phone width. Check that no Task 8 functionality was broken.
- [ ] **Step 3: Commit** `style: light blue/gray theme with YouTube red accents`

### Task 10: Documentation

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Update** the README: new accepted inputs, transcript option (original language, no timestamps, videos without subtitles), `outputs/<source>_<date>/` folder and `OUTPUTS_DIR`, period filter per kind, limitations (rate limiting, no translation, local app).
- [ ] **Step 2: Run** `uv run pytest -v` → everything PASS (final verification).
- [ ] **Step 3: Commit** `docs: document playlists, videos and transcripts`
