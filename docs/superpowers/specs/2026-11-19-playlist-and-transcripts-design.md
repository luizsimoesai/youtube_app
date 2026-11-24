# Playlists, single videos and transcripts — Design

Date: 2026-11-19 · Extends `2026-07-21-youtube-channel-scraper-webapp-design.md`

## Intent

The user wants to study the content of YouTube videos. Today the app only lists
channel metadata. It will also accept **playlists** and **single videos**, and
optionally extract the **transcript**, writing everything to an organized
folder on disk, ready to open in an editor or note-taking tools.

## Goals

- The same input box accepts a channel, playlist or video; the type is detected from the URL.
- The period filter applies to channels and playlists.
- Optional transcript (checkbox, off by default), for a single video or all videos of the playlist/channel.
- Output organized in `outputs/<source>_<date>/`.
- Still no Google API, no key and no cost (only `yt-dlp`).

## Non-goals

- Timestamps in the transcript (decided: running text).
- Subtitle translation or audio transcription (Whisper etc.).
- Video download.
- Remote deployment support (writing to disk assumes a local app).
- Touching the old loose files in `outputs/`.

## Anti-goals

- Changing the current behavior when the transcript is off (no folder is created, responses and CSV identical to today's, except for new optional fields).
- Weakening the existing protections: YouTube host validation (SSRF) and CSV formula neutralization, which now also covers the transcript.

## Approaches considered

File output:
- **A. Write to a folder in the project (chosen).** Fits studying (search in the editor); simple.
- B. Zip downloaded by the browser. More portable, but requires unzipping.
- C. Both. More code; could become a future evolution.

Obtaining the transcript:
- **`yt-dlp`'s own subtitles (chosen).** Same library, no cost, reuses the `extract_info` already done per video.
- Extra transcript library: one more dependency, same data source.
- Whisper: high cost and time, out of scope.

## Design

### Input type detection
`normalize_channel_url` becomes a classifier that returns `(kind, url)` with `kind` in `channel | playlist | video`, keeping the host validation.
- `/playlist` path with `list=` → playlist.
- `watch?v=`, `youtu.be/<id>`, `/shorts/<id>` → video (if the URL has both `v=` and `list=`, it is treated as a video; my decision, it is what the user pasted).
- Anything else, `@handle` or a name → channel, as today (appends `/videos`).

### Listing and period filter
- Channel: same as today, including the `break` at the first video older than the start.
- Playlist: listed via `extract_flat`; **no `break`** (arbitrary order), each video is filtered individually with `continue`.
- Single video: a one-item list; the period filter is ignored (my decision).

### Transcript
In each video's `extract_info` (already run to get the details), when `include_transcript` is on:
1. Find the original language: the video's `language` field or the `automatic_captions` key ending in `-orig`.
2. Choose the **manual** subtitle in that language; if there is none, the **automatic** one in the same language. Never translate; English stays English.
3. Download the `json3` format through the `yt-dlp` session itself and convert it into running text (joins events, removes line breaks and duplicates, no timestamps).
4. No subtitle → `transcript_status = "unavailable"`; the video stays in the result.

Each item gains `transcript` (text or null), `transcript_status` (`ok` | `unavailable`) and `transcript_language`.

### Output folder
Written by the worker at the end of the job, only when the transcript is on:
```
outputs/<source-name>_<YYYY-MM-DD>/
  index.md            list of videos with links to the files
  videos.json
  videos.csv
  2026-03-14_video-title_<id>.md   title, date, URL, language, description, transcript
```
- Source name = title of the channel/playlist/video, sanitized (`[a-z0-9-]`, limited length). File names are sanitized the same way (no `/`, `..`, nothing raw from YouTube).
- Folder collision → suffix `-2`, `-3`.
- Root configurable through the `OUTPUTS_DIR` environment variable (default: the project's `outputs/`). `outputs/` goes into `.gitignore`.
- The job status returns `output_dir` and the screen shows the path.

### API and models
- `ExtractRequest`: keeps `channel` (compatibility) and gains `include_transcript: bool = False`.
- `VideoItem`: new optional fields above. The CSV only includes the `transcript` column when on; the formula neutralizer now covers it.
- `JobStatusResponse`: gains optional `output_dir` and `source_kind`.

### Interface
- The field label becomes "Channel, playlist or video (URL, @handle or name)".
- "Include transcript" checkbox.
- The table gains a transcript column (status + preview); shows the folder path at the end.
- The period section stays visible for channel/playlist; for a single video the filter is ignored and the screen says so.

### Errors
- Private, nonexistent or empty playlist → clear error, like today's `ChannelNotFoundError`.
- A transcript failure for one video does not bring down the job: that video becomes `unavailable`.
- Failure to write files → the job ends with an error message, but the in-memory results remain accessible.

## Constraints

- The one-job-at-a-time limit remains (FIFO queue), because of YouTube rate limiting. Each video gains one extra request with transcript.
- In-memory results expire in 1 h; the folder on disk does not expire.

## Tests (TDD, `yt_dlp` mocked)

URL classification (channel, playlist, video, invalid host), period filter on a playlist without `break`, subtitle choice (manual > automatic, original language, no subtitle), json3 → text conversion, name sanitization, folder structure and collisions, CSV with transcript and neutralized formulas, and unchanged behavior with the transcript off.

## Left to the implementer

Details of the `.md` and `index.md` format, name length limit, a small pause between subtitle requests, and how the screen displays long previews.
