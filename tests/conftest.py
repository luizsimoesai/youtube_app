import pytest

from app.jobs import job_store


@pytest.fixture(autouse=True)
def isolate_job_store():
    original_extract_fn = job_store._extract_fn
    job_store._jobs = {}
    yield
    job_store._extract_fn = original_extract_fn
    job_store._jobs = {}
