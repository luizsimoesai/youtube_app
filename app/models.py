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
