# YouTube Scraper

Web application to extract titles, descriptions, publication dates and,
optionally, transcripts from YouTube videos. The input can be a channel, a
playlist or a single video, and extraction uses `yt-dlp` (it does not depend on
the official YouTube Data API, so there is no API key and no cost).

It runs locally: a FastAPI backend processes the extraction in the background
and a plain HTML/CSS/JS page shows the progress and the results, which can be
exported as JSON or CSV.

## Requirements

- Python 3.12+
- [Node.js](https://nodejs.org/) 22+ available on your `PATH` (`yt-dlp` uses it
  to solve YouTube's JavaScript challenges)
- [uv](https://docs.astral.sh/uv/) (recommended) or pip

## Installation

Clone the repository:

```bash
git clone https://github.com/luizsimoesai/youtube_app.git
cd youtube_app
```

Then, with `uv` (recommended):

```bash
uv sync
```

Or with plain pip:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Running

```bash
uv run uvicorn app.main:app --reload
```

If you installed with pip, activate the virtual environment and run
`uvicorn app.main:app --reload`.

Open http://127.0.0.1:8000 in your browser.

## Usage

1. Enter the source in the "Channel, playlist or video" field. It accepts:
   - **Channel**: the full channel URL, `@handle`, or a name without `@`.
   - **Playlist**: a URL in the format `https://www.youtube.com/playlist?list=...`.
   - **Single video**: a `youtube.com/watch?v=...`, `youtu.be/...` or
     `youtube.com/shorts/...` URL.
2. Choose a period shortcut or "Custom" with specific dates.
   The filter applies to channels and playlists; for a single video it is ignored.
3. Optionally check "Include transcript" (see the section below).
4. Click "Fetch videos" and follow the progress.
5. When it finishes, review the video list and export it as JSON or CSV.

## Transcripts

With "Include transcript" checked, the app fetches the subtitles of each video:

- It uses the video's **original language**. There is no translation.
- It prefers **manual** subtitles; if there are none, it uses the **automatic** ones.
- The text is one continuous block, **without timestamps**.
- Videos with no subtitles available are marked **"No transcript"** on screen
  and do not interrupt the extraction.

In the JSON and CSV exports, the transcript fields (`transcript`,
`transcript_language`, `transcript_status`) only appear when the option was
checked.

## Output folder

When the transcript option is checked, the app also writes a local folder with
the complete result:

```
outputs/<source>_<YYYY-MM-DD>/
├── index.md        # list of videos with links to each file
├── videos.json     # same content as the JSON export
├── videos.csv      # same content as the CSV export
└── 2026-01-15_video-title_ID.md   # one file per video
```

- `<source>` is the name of the channel, playlist or video, as a slug. If the
  folder already exists on the same day, a new one is created with a suffix
  (`-2`, `-3`, ...).
- Each `.md` contains the title, date, URL, transcript language, description and
  transcript (or a notice that it is not available).
- The root can be changed with the `OUTPUTS_DIR` environment variable. Without
  it, the `outputs/` folder at the project root is used. The `outputs/` folder is
  in `.gitignore`. A relative `OUTPUTS_DIR` is resolved from the directory the
  server was started in.
- If writing the folder fails, the job still finishes, with the results
  available and a warning on screen (the folder is not created).
- The folder is written only to the disk of the machine where the app runs.

## API

The web page uses a small HTTP API that can also be called directly
(interactive docs at http://127.0.0.1:8000/docs):

| Method | Endpoint | Description |
| --- | --- | --- |
| `POST` | `/api/extract` | Queues an extraction and returns a `job_id` |
| `GET` | `/api/status/{job_id}` | Status, progress and skipped videos |
| `GET` | `/api/results/{job_id}` | Extracted videos, once the job is done |
| `GET` | `/api/export/{job_id}?format=json\|csv` | Downloads the results |

```bash
curl -X POST http://127.0.0.1:8000/api/extract \
  -H "Content-Type: application/json" \
  -d '{"channel": "@channelname", "start_date": "2026-01-01", "end_date": "2026-01-31", "include_transcript": true}'
```

Only `channel` is required; it accepts the same inputs as the web page.

## Project structure

```
app/
├── main.py        # FastAPI app and API endpoints
├── jobs.py        # background job queue
├── extractor.py   # yt-dlp extraction and transcripts
├── exports.py     # CSV export
├── output.py      # output folder writer
├── models.py      # API schemas
└── static/        # web page
tests/             # test suite
```

## Running the tests

```bash
uv run pytest
```

## Known limitations

- **Rate limiting**: `yt-dlp` reads public YouTube pages, without the official
  API. Extracting large channels or fetching transcripts for many videos makes
  several requests per video, and YouTube may temporarily throttle or refuse
  access. Use it sparingly and with shorter periods when errors occur.
- **No translation**: the transcript is only in the video's original language.
- **No transcript**: videos with no manual or automatic subtitles, or with
  subtitles unavailable to `yt-dlp`, appear as "No transcript".
- **No timestamps**: the transcript is running text, without time markers.
- **Local output folder**: the `outputs/` folder is written only to the computer
  where the app runs. There is no automatic upload or sharing.
- **Results in memory**: job results are kept in memory and expire 1 hour after
  completion. After that, the screen and the downloads through the app stop
  working, but the folder in `outputs/` remains on disk.
- Only one extraction runs at a time (FIFO queue) to reduce the risk of
  rate limiting.
- It does not download videos or audio: only metadata (title, description, date,
  URL) and, if checked, the transcript.

## License

Released under the [MIT License](LICENSE): you are free to use, copy, modify and
distribute this project, including commercially, as long as the copyright and
license notice are kept.
