from datetime import UTC, datetime

from .models import JobStatus, MediaJob


def status_entry(status: JobStatus, at: datetime | None = None) -> dict:
    return {"status": status.value, "at": (at or datetime.now(UTC)).isoformat()}


def transition(job: MediaJob, status: JobStatus, error: str | None = None) -> None:
    job.status = status
    job.status_history = [*(job.status_history or []), status_entry(status)]
    job.processing_error = error


def expired(job: MediaJob) -> bool:
    return job.expires_at.replace(tzinfo=UTC) <= datetime.now(UTC)
