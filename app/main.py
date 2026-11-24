import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.exports import build_csv
from app.extractor import classify_source
from app.jobs import job_store
from app.models import ExtractRequest, ExtractResponse, JobStatusResponse, VideoItem

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # asyncio.Queue binds permanently to the first event loop that touches
    # it. job_store is a process-wide singleton, so a fresh queue must be
    # created on each app startup (real deployments start once; tests using
    # TestClient spin up a new event loop per "with" block against the same
    # singleton, which would otherwise crash the worker loop).
    job_store._queue = asyncio.Queue()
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


def _validate_date_format(value: Optional[str]) -> None:
    if value is None:
        return
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail="Invalid date. Use the YYYY-MM-DD format."
        ) from exc


@app.post("/api/extract", response_model=ExtractResponse)
async def extract(request: ExtractRequest) -> ExtractResponse:
    try:
        kind, channel_url = classify_source(request.channel)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    _validate_date_format(request.start_date)
    _validate_date_format(request.end_date)

    job_id = job_store.create_job(
        channel_url,
        kind,
        request.start_date,
        request.end_date,
        request.include_transcript,
    )
    return ExtractResponse(job_id=job_id)


@app.get("/api/status/{job_id}", response_model=JobStatusResponse)
async def status(job_id: str) -> JobStatusResponse:
    job = job_store.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found or expired.")
    return JobStatusResponse(
        status=job.status,
        processed=job.processed,
        total=job.total,
        error_message=job.error_message,
        output_dir=job.output_dir,
        source_kind=job.kind,
        skipped=job.skipped,
    )


@app.get("/api/results/{job_id}", response_model=list[VideoItem])
async def results(job_id: str) -> list[dict]:
    job = job_store.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found or expired.")
    if job.status != "done":
        raise HTTPException(
            status_code=409, detail=f"Job not finished yet (status: {job.status})."
        )
    return job.results


@app.get("/api/export/{job_id}")
async def export(job_id: str, format: str = "json"):
    job = job_store.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found or expired.")
    if job.status != "done":
        raise HTTPException(
            status_code=409, detail=f"Job not finished yet (status: {job.status})."
        )

    if format == "csv":
        return Response(
            content=build_csv(job.results, job.include_transcript),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=videos_{job_id}.csv"},
        )

    if format == "json":
        return JSONResponse(
            content=job.results,
            headers={"Content-Disposition": f"attachment; filename=videos_{job_id}.json"},
        )

    raise HTTPException(status_code=422, detail="Invalid format. Use 'json' or 'csv'.")
