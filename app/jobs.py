import asyncio
import time
import uuid
from datetime import date
from dataclasses import dataclass, field
from typing import Callable, Optional

from app.extractor import ChannelNotFoundError, extract_source
from app.output import get_outputs_root, write_output_folder

JOB_TTL_SECONDS = 60 * 60
SWEEP_INTERVAL_SECONDS = 5 * 60


@dataclass
class JobRecord:
    job_id: str
    channel_url: str
    start_date: Optional[str]
    end_date: Optional[str]
    kind: str = "channel"
    include_transcript: bool = False
    source_title: str = ""
    output_dir: Optional[str] = None
    status: str = "pending"
    processed: int = 0
    total: int = 0
    results: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    error_message: Optional[str] = None
    finished_at: Optional[float] = None


class JobStore:
    def __init__(self, extract_fn: Callable = extract_source):
        self._jobs: dict[str, JobRecord] = {}
        self._queue: "asyncio.Queue[str]" = asyncio.Queue()
        self._extract_fn = extract_fn

    def create_job(
        self,
        channel_url: str,
        kind: str,
        start_date: Optional[str],
        end_date: Optional[str],
        include_transcript: bool = False,
    ) -> str:
        job_id = uuid.uuid4().hex
        self._jobs[job_id] = JobRecord(
            job_id=job_id,
            channel_url=channel_url,
            start_date=start_date,
            end_date=end_date,
            kind=kind,
            include_transcript=include_transcript,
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
            result = await asyncio.to_thread(
                self._extract_fn,
                job.channel_url,
                job.kind,
                job.start_date,
                job.end_date,
                job.include_transcript,
                on_progress,
            )
            job.results = result.videos
            job.skipped = result.skipped
            job.source_title = result.source_title
            if job.include_transcript:
                try:
                    path = await asyncio.to_thread(
                        write_output_folder,
                        get_outputs_root(),
                        job.source_title,
                        job.results,
                        date.today(),
                        job.skipped,
                    )
                    job.output_dir = str(path)
                except Exception as exc:
                    job.output_dir = None
                    job.error_message = (
                        f"Extraction finished, but writing the output folder failed: {exc}"
                    )
            job.status = "done"
        except ChannelNotFoundError as exc:
            job.status = "error"
            job.error_message = str(exc)
        except Exception as exc:
            job.status = "error"
            job.error_message = f"Failed to extract videos: {exc}"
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
