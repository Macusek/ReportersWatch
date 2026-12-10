"""Storage locators never trust filesystem paths from clients, queues or metadata."""

from pathlib import Path
from uuid import UUID

from .config import Settings
from .models import MediaJob


def canonical_uuid(value: str) -> str:
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError("Invalid job identifier")
    return value


def object_path(settings: Settings, job: MediaJob, draft: bool = False) -> Path:
    job_id = canonical_uuid(str(job.id))
    if draft:
        expected = f"drafts/{job_id}-v{job.version}.rwenc"
        key = job.draft_object_key
        allowed = {expected}
    else:
        key = job.encrypted_object_key
        allowed = {f"originals/{job_id}.rwenc", f"{job_id}.rwenc"}
    if key not in allowed:
        raise ValueError("Encrypted object is unavailable")
    base = settings.storage_dir.resolve()
    result = base / key
    if result.is_symlink() or base not in result.resolve().parents or not result.is_file():
        raise ValueError("Encrypted object is unavailable")
    return result
