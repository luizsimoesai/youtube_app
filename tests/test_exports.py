import pytest
import csv
import io

from app.exports import build_csv, sanitize_csv_field

ROW = {
    "id": "a",
    "title": "T",
    "description": "D",
    "upload_date": "20240101",
    "url": "u",
    "transcript": "hello",
    "transcript_language": "en",
    "transcript_status": "ok",
}


def test_build_csv_without_transcript_has_original_columns():
    out = build_csv([ROW], False)
    assert out.splitlines()[0] == "id,title,description,upload_date,url"


def test_build_csv_with_transcript_adds_columns():
    out = build_csv([ROW], True)
    assert out.splitlines()[0] == (
        "id,title,description,upload_date,url,"
        "transcript_language,transcript_status,transcript"
    )
    row = next(csv.DictReader(io.StringIO(out)))
    assert row["transcript"] == "hello" and row["transcript_language"] == "en"


def test_build_csv_handles_missing_transcript_fields():
    base = {k: ROW[k] for k in ("id", "title", "description", "upload_date", "url")}
    row = next(csv.DictReader(io.StringIO(build_csv([base], True))))
    assert row["transcript"] == ""


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@"])
def test_build_csv_neutralizes_formula_in_transcript(prefix):
    evil = f'{prefix}HYPERLINK("http://x","y")'
    out = build_csv([{**ROW, "transcript": evil}], True)
    row = next(csv.DictReader(io.StringIO(out)))
    assert row["transcript"].startswith("'")


def test_sanitize_csv_field():
    assert sanitize_csv_field("=1") == "'=1"
    assert sanitize_csv_field("ok") == "ok"
