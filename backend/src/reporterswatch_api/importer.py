"""Bounded import with raw staging restricted to a verified tmpfs."""

import os
import sys
import tempfile
import threading
import unicodedata
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import HTTPException, Request
from media_core.diagnostics import MediaDependencyUnavailable, MediaError, MediaErrorCode
from media_core.probe import validate_file
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from .auth import audit
from .config import Settings
from .diagnostics import MediaRequestError
from .lifecycle import status_entry, transition
from .models import JobStatus, MediaJob, User
from .queueing import enqueue_job
from .security import encrypt_original, key_bytes
from .worker_status import readiness

IMPORT_LOCK = threading.Lock()


def material_display_name(filename: str) -> str | None:
    basename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    normalized = unicodedata.normalize("NFC", basename)
    safe = "".join(char for char in normalized if not unicodedata.category(char).startswith("C"))
    safe = safe.strip()[:160]
    return safe if safe and safe not in {".", ".."} else None


def verified_tmpfs(directory: Path) -> bool:
    if sys.platform != "linux" or not directory.is_dir():
        return False
    try:
        resolved = directory.resolve(strict=True)
        candidates = []
        for line in Path("/proc/self/mountinfo").read_text().splitlines():
            left, right = line.split(" - ", 1)
            fields = left.split()
            mount = Path(fields[4].replace("\\040", " "))
            if resolved == mount or mount in resolved.parents:
                candidates.append((len(str(mount)), right.split()[0]))
        return bool(candidates) and max(candidates)[1] == "tmpfs"
    except (OSError, ValueError):
        return False


async def import_job(
    request: Request,
    db: Session,
    user: User,
    settings: Settings,
    safety_check: Callable[[Path], bool] = verified_tmpfs,
    enqueue: Callable[[Settings, str], None] = enqueue_job,
) -> MediaJob:
    try:
        key = key_bytes(settings)
    except ValueError:
        raise HTTPException(503, "Lokalny klucz szyfrowania jest niedostępny.") from None
    if not safety_check(settings.temp_dir):
        raise HTTPException(503, "Bezpieczny bufor tmpfs jest niedostępny. Import zablokowany.")
    if not IMPORT_LOCK.acquire(blocking=False):
        raise HTTPException(429, "Inny import jest w toku. Spróbuj ponownie później.")
    raw = None
    encrypted = None
    form = None
    committed = False
    try:

        async def bounded_stream():
            total = 0
            async for chunk in request.stream():
                total += len(chunk)
                if total > settings.max_upload_bytes + 65536:
                    raise MediaRequestError(
                        413,
                        MediaErrorCode.RESOURCE_BUDGET_EXCEEDED,
                        "Przekroczono limit importu. Wybierz mniejszy plik.",
                    )
                yield chunk

        parser = MultiPartParser(
            request.headers, bounded_stream(), max_files=1, max_fields=4, max_part_size=4096
        )
        # Never roll a raw multipart file to the OS default temporary directory.
        parser.spool_max_size = settings.max_upload_bytes + 65537
        try:
            form = await parser.parse()
        except (MultiPartException, ValueError):
            raise HTTPException(422, "Nieprawidłowy formularz importu.") from None
        if set(form.keys()) - {"file", "features", "reporter_profile_id"}:
            raise HTTPException(422, "Nieznane pole formularza.")
        file = form.get("file")
        if not isinstance(file, UploadFile) or len(form.getlist("file")) != 1:
            raise HTTPException(422, "Wymagany jeden plik.")
        if file.size is None or file.size > settings.max_upload_bytes:
            raise MediaRequestError(
                413,
                MediaErrorCode.RESOURCE_BUDGET_EXCEEDED,
                "Przekroczono limit importu. Wybierz mniejszy plik.",
            )
        features = form.getlist("features")
        if not features or any(v not in ("FACE", "TEXT", "VOICE") for v in features):
            raise HTTPException(422, "Wybierz co najmniej jedną poprawną cechę.")
        profile = form.get("reporter_profile_id") or None
        if profile not in (None, "demo-reporter") or len(form.getlist("reporter_profile_id")) > 1:
            raise HTTPException(422, "Nieprawidłowy profil reportera.")
        descriptor, name = tempfile.mkstemp(prefix="import-", dir=settings.temp_dir)
        raw = Path(name)
        new_at = datetime.now(UTC)
        with os.fdopen(descriptor, "wb") as output:
            while chunk := await file.read(1024 * 1024):
                output.write(chunk)
        try:
            validating_at = datetime.now(UTC)
            metadata = await run_in_threadpool(validate_file, raw, file.filename or "")
        except MediaError as error:
            status = 503 if isinstance(error, MediaDependencyUnavailable) else 422
            raise MediaRequestError(status, error.code) from None
        if settings.require_worker_readiness:
            incompatible = {"FACE", "TEXT"} & set(features) if not metadata.video_codec else set()
            if incompatible or ("VOICE" in features and not metadata.audio_codec):
                raise HTTPException(
                    422, "Wybrane cechy wymagają odpowiedniej ścieżki obrazu lub dźwięku."
                )
            state = await run_in_threadpool(readiness, settings)
            if not state.worker_ready:
                raise MediaRequestError(503, MediaErrorCode.WORKER_UNAVAILABLE)
            unavailable = {
                "FACE": MediaErrorCode.REQUIRED_LOCAL_MEDIA_ADAPTER_UNAVAILABLE,
                "TEXT": MediaErrorCode.OCR_ADAPTER_UNAVAILABLE,
                "VOICE": MediaErrorCode.ASR_ADAPTER_UNAVAILABLE,
            }
            for feature in features:
                if not getattr(state, feature):
                    raise MediaRequestError(503, unavailable[feature])
        job_id = uuid.uuid4()
        original_dir = settings.storage_dir / "originals"
        original_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        encrypted = original_dir / f"{job_id}.rwenc"
        checksum = await run_in_threadpool(encrypt_original, raw, encrypted, key, str(job_id))
        raw.unlink()
        raw = None
        now = datetime.now(UTC)
        from .retention import retention_seconds

        lifetime = retention_seconds(db, settings.retention_seconds)
        job = MediaJob(
            id=job_id,
            owner_id=user.id,
            status=JobStatus.QUEUED,
            status_history=[
                status_entry(JobStatus.NEW, new_at),
                status_entry(JobStatus.VALIDATING, validating_at),
                status_entry(JobStatus.QUEUED, now),
            ],
            selected_features=list(dict.fromkeys(features)),
            reporter_profile_id=profile,
            media_metadata=metadata.model_dump(),
            encrypted_object_key=f"originals/{encrypted.name}",
            size_bytes=file.size,
            source_extension=Path(file.filename or "").suffix.lower(),
            display_name=material_display_name(file.filename or ""),
            checksum=checksum,
            created_at=new_at,
            expires_at=new_at + timedelta(seconds=lifetime),
        )
        db.add(job)
        audit(db, "IMPORT", "QUEUED", user.id, job_id)
        db.commit()
        committed = True
        try:
            # Committed metadata is visible before a worker can consume the UUID.
            await run_in_threadpool(enqueue, settings, str(job_id))
        except Exception:
            db.refresh(job)
            if job.status == JobStatus.QUEUED:
                transition(
                    job, JobStatus.FAILED, "Kolejka jest niedostępna. Przetwarzanie nie ruszyło."
                )
                audit(db, "QUEUE", "FAILED", user.id, job.id)
                db.commit()
        db.refresh(job)
        return job
    except HTTPException:
        db.rollback()
        raise
    except (FileNotFoundError, ImportError):
        db.rollback()
        raise HTTPException(503, "Lokalny adapter przetwarzania jest niedostępny.") from None
    except Exception:
        db.rollback()
        raise HTTPException(503, "Import nie został zapisany. Spróbuj ponownie później.") from None
    finally:
        cleanup_failed = False
        try:
            for path in (raw, encrypted if not committed else None):
                if path is not None:
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        cleanup_failed = True
            if form is not None:
                await form.close()
        finally:
            IMPORT_LOCK.release()
        if cleanup_failed:
            try:
                audit(db, "IMPORT_CLEANUP", "FAILED", user.id)
                db.commit()
            except Exception:
                db.rollback()
            raise HTTPException(
                503, "Nie udało się usunąć bufora importu. Wymagana kontrola administratora."
            )
