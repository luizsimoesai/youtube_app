from typing import Literal, Optional

from pydantic import BaseModel


class ExtractRequest(BaseModel):
    channel: str
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    include_transcript: bool = False


class ExtractResponse(BaseModel):
    job_id: str


JobStatus = Literal["pending", "running", "done", "error"]


class SkippedVideo(BaseModel):
    id: str
    url: str


class JobStatusResponse(BaseModel):
    status: JobStatus
    processed: int
    total: int
    error_message: Optional[str] = None
    output_dir: Optional[str] = None
    source_kind: Optional[str] = None
    skipped: list[SkippedVideo] = []


class VideoItem(BaseModel):
    id: str
    title: str
    description: str
    upload_date: str
    url: str
    transcript: Optional[str] = None
    transcript_language: Optional[str] = None
    transcript_status: Optional[str] = None
