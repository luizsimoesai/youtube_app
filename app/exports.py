import csv
import io

BASE_FIELDNAMES = ["id", "title", "description", "upload_date", "url"]
TRANSCRIPT_FIELDNAMES = ["transcript_language", "transcript_status", "transcript"]
SANITIZED_FIELDS = ("title", "description", "transcript")
CSV_FORMULA_TRIGGER_CHARS = ("=", "+", "-", "@")


def sanitize_csv_field(value):
    if isinstance(value, str) and value.startswith(CSV_FORMULA_TRIGGER_CHARS):
        return f"'{value}"
    return value


def build_csv(rows: list[dict], include_transcript: bool) -> str:
    fieldnames = BASE_FIELDNAMES + (TRANSCRIPT_FIELDNAMES if include_transcript else [])
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        sanitized = dict(row)
        for field_name in SANITIZED_FIELDS:
            if field_name in sanitized:
                sanitized[field_name] = sanitize_csv_field(sanitized[field_name])
        writer.writerow(sanitized)
    return buffer.getvalue()
