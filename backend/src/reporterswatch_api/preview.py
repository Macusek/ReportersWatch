"""Authenticated draft-only preview; plaintext is never streamed before GCM finalization."""

import re
import shutil
import tempfile
import time
from datetime import UTC
from pathlib import Path

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session
from starlette.responses import StreamingResponse

from .auth import audit
from .config import Settings
from .importer import verified_tmpfs
from .lifecycle import expired, transition
from .models import AuthSession, JobStatus, MediaJob
from .security import decrypt_verified, key_bytes, token_hash
from .storage import object_path


def require_review(job: MediaJob) -> None:
    if expired(job) or job.status == JobStatus.EXPIRED:
        raise HTTPException(410, "Termin retencji upłynął.")
    if job.status != JobStatus.IN_REVIEW or not job.draft_object_key or not job.review_report:
        raise HTTPException(409, "Bezpieczny wynik roboczy nie jest dostępny.")


def byte_range(value: str | None, size: int) -> tuple[int, int, bool]:
    if value is None:
        return 0, size - 1, False
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", value)
    if match is None or not any(match.groups()):
        raise ValueError("Invalid range")
    left, right = match.groups()
    if not left:
        suffix = int(right)
        if suffix <= 0:
            raise ValueError("Invalid range")
        return max(0, size - suffix), size - 1, True
    start = int(left)
    end = min(int(right), size - 1) if right else size - 1
    if start >= size or start > end:
        raise ValueError("Invalid range")
    return start, end, True


class TemporaryPreviewResponse(StreamingResponse):
    def __init__(self, *args, directory: Path, **kwargs):
        self.directory = directory
        super().__init__(*args, **kwargs)

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            shutil.rmtree(self.directory)


def draft_preview(
    request: Request, db: Session, job: MediaJob, settings: Settings, safety_check=verified_tmpfs
):
    require_review(job)
    if not safety_check(settings.temp_dir):
        raise HTTPException(503, "Bezpieczny bufor podglądu jest niedostępny.")
    directory = None
    handed_off = False
    try:
        try:
            source = object_path(settings, job, draft=True)
        except ValueError:
            raise HTTPException(409, "Wynik roboczy jest niedostępny.") from None
        directory = Path(tempfile.mkdtemp(prefix="preview-", dir=settings.temp_dir))
        output = directory / "draft"
        try:
            decrypt_verified(source, output, key_bytes(settings), f"{job.id}:{job.version}")
        except ValueError:
            transition(
                job,
                JobStatus.SAFE_BLOCKED,
                "Integralność wyniku roboczego nie została potwierdzona.",
            )
            job.review_report = None
            job.draft_object_key = None
            audit(db, "PREVIEW", "SAFE_BLOCKED", object_id=job.id)
            db.commit()
            raise HTTPException(
                409, "Nie potwierdzono integralności wyniku. Podgląd zablokowany."
            ) from None
        size = output.stat().st_size
        require_review(job)
        session = db.get(AuthSession, token_hash(request.cookies.get("rw_session", "")))
        if session is None or session.expires_epoch <= int(time.time()):
            raise HTTPException(401, "Sesja wygasła.")
        deadline = min(job.expires_at.replace(tzinfo=UTC).timestamp(), session.expires_epoch)
        if size <= 0:
            raise HTTPException(409, "Wynik roboczy jest pusty.")
        try:
            start, end, partial = byte_range(request.headers.get("range"), size)
        except ValueError:
            raise HTTPException(
                416,
                "Zakres podglądu jest nieprawidłowy.",
                headers={"Content-Range": f"bytes */{size}"},
            ) from None

        def content():
            with output.open("rb") as stream:
                stream.seek(start)
                remaining = end - start + 1
                while remaining:
                    if time.time() >= deadline:
                        return
                    chunk = stream.read(min(65536, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    yield chunk

        headers = {
            "Accept-Ranges": "bytes",
            "Content-Length": str(end - start + 1),
            "Cache-Control": "private, no-store",
            "Content-Disposition": "inline",
            "X-Content-Type-Options": "nosniff",
        }
        if partial:
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        response = TemporaryPreviewResponse(
            content(),
            status_code=206 if partial else 200,
            media_type=job.review_report["media_type"],
            headers=headers,
            directory=directory,
        )
        handed_off = True
        return response
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "Podgląd jest chwilowo niedostępny.") from None
    finally:
        if directory is not None and not handed_off:
            shutil.rmtree(directory)
