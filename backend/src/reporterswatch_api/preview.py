"""Authenticated immutable binary versions, fully verified GCM before any bytes."""

import re
import shutil
import tempfile
import time
from datetime import UTC
from pathlib import Path

from fastapi import HTTPException, Request
from media_core.models import TimeRange
from media_core.probe import probe, run_decode
from media_core.video import TIME_BASE
from sqlalchemy.orm import Session
from starlette.responses import StreamingResponse

from .auth import audit, synthetic_clip_allowed, test_account_allowed
from .config import Settings
from .diagnostics import require_protected_draft
from .importer import verified_tmpfs
from .lifecycle import expired, transition
from .models import AuthSession, JobStatus, MediaJob, Role, User
from .security import decrypt_verified, key_bytes, token_hash
from .storage import object_path

READY = (JobStatus.IN_REVIEW, JobStatus.APPROVED, JobStatus.EXPORTED)


def require_review(job):
    if expired(job) or job.status == JobStatus.EXPIRED:
        raise HTTPException(410, "Termin retencji upłynął.")
    if job.status not in READY or not job.draft_object_key or not job.review_report:
        raise HTTPException(409, "Bezpieczny wynik roboczy nie jest dostępny.")


def byte_range(value, size):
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
    def __init__(self, *args, directory: Path, after_cleanup=None, **kwargs):
        self.directory = directory
        self.after_cleanup = after_cleanup
        super().__init__(*args, **kwargs)

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            try:
                shutil.rmtree(self.directory)
            finally:
                if self.after_cleanup:
                    self.after_cleanup()


def draft_preview(
    request: Request,
    db: Session,
    job: MediaJob,
    settings: Settings,
    safety_check=verified_tmpfs,
    original=False,
    attachment=False,
    expected_version=None,
    on_ready=None,
    after_cleanup=None,
    original_clip: TimeRange | None = None,
):
    if original:
        if expired(job) or job.status == JobStatus.EXPIRED:
            raise HTTPException(410, "Termin retencji upłynął.")
    else:
        require_review(job)
        require_protected_draft(job)
    captured_version = job.version
    if not safety_check(settings.temp_dir):
        raise HTTPException(503, "Bezpieczny bufor podglądu jest niedostępny.")
    directory = None
    handed_off = False
    try:
        try:
            source = object_path(settings, job, draft=not original)
        except ValueError:
            raise HTTPException(409, "Materiał jest niedostępny.") from None
        directory = Path(
            tempfile.mkdtemp(
                prefix=f"{'recover' if original else 'preview'}-{job.id}-", dir=settings.temp_dir
            )
        )
        output = directory / "binary"
        try:
            decrypt_verified(
                source,
                output,
                key_bytes(settings),
                str(job.id) if original else f"{job.id}:{captured_version}",
            )
        except ValueError:
            if not original:
                transition(
                    job, JobStatus.SAFE_BLOCKED, "Integralność wyniku nie została potwierdzona."
                )
                job.review_report = None
                job.draft_object_key = None
                job.approved_version = None
            auth_session = db.get(AuthSession, token_hash(request.cookies.get("rw_session", "")))
            audit(
                db,
                "RECOVER" if original else "PREVIEW",
                "INTEGRITY_DENIED",
                auth_session.user_id if auth_session else None,
                object_id=job.id,
            )
            db.commit()
            raise HTTPException(409, "Nie potwierdzono integralności materiału.") from None
        if original_clip:
            excerpt = directory / "excerpt.mp4"
            run_decode(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-xerror",
                    "-threads",
                    "1",
                    "-protocol_whitelist",
                    "file",
                    "-enable_drefs",
                    "0",
                    "-i",
                    str(output),
                    "-ss",
                    f"{original_clip.start_ms / 1000:.3f}",
                    "-t",
                    f"{(original_clip.end_ms - original_clip.start_ms) / 1000:.3f}",
                    "-map",
                    "0:v:0",
                    "-an",
                    "-sn",
                    "-dn",
                    "-fps_mode",
                    "passthrough",
                    "-map_metadata",
                    "-1",
                    "-map_chapters",
                    "-1",
                    "-c:v",
                    "libx264",
                    # Preserve closely spaced VFR timestamps through the encoder.
                    "-enc_time_base",
                    f"{TIME_BASE.numerator}:{TIME_BASE.denominator}",
                    "-threads",
                    "1",
                    "-preset",
                    "ultrafast",
                    "-pix_fmt",
                    "yuv420p",
                    "-movflags",
                    "+faststart",
                    str(excerpt),
                ],
                timeout=60,
            )
            if not probe(excerpt).video_codec:
                raise HTTPException(422, "Wybrany fragment nie zawiera klatki wideo.")
            output.unlink()
            output = excerpt
        size = output.stat().st_size
        if expired(job):
            raise HTTPException(410, "Termin retencji upłynął.")
        if not original or original_clip:
            require_review(job)
        session_hash = token_hash(request.cookies.get("rw_session", ""))
        session = db.get(AuthSession, session_hash)
        if session is None or session.expires_epoch <= int(time.time()):
            raise HTTPException(401, "Sesja wygasła.")
        deadline = min(job.expires_at.replace(tzinfo=UTC).timestamp(), session.expires_epoch)
        if size <= 0:
            raise HTTPException(409, "Materiał jest pusty.")
        try:
            start, end, partial = byte_range(
                None if attachment or original_clip else request.headers.get("range"), size
            )
        except ValueError:
            raise HTTPException(
                416,
                "Zakres podglądu jest nieprawidłowy.",
                headers={"Content-Range": f"bytes */{size}"},
            ) from None
        if on_ready:
            on_ready()
        engine = db.get_bind()
        captured_id = job.id

        def content():
            with output.open("rb") as stream:
                stream.seek(start)
                remaining = end - start + 1
                while remaining:
                    if time.time() >= deadline:
                        return
                    with Session(engine) as check:
                        current = check.get(MediaJob, captured_id)
                        active = check.get(AuthSession, session_hash)
                        actor = check.get(User, active.user_id) if active else None
                        if (
                            current is None
                            or expired(current)
                            or active is None
                            or active.expires_epoch <= time.time()
                            or actor is None
                            or not actor.active
                            or (
                                not actor.mfa_enabled
                                and not (
                                    synthetic_clip_allowed(settings, request, actor)
                                    if original_clip
                                    else not original
                                    and test_account_allowed(settings, request, actor)
                                )
                            )
                        ):
                            return
                        if (not original or original_clip) and (
                            actor.role == Role.ORIGINAL_RECOVERY
                            or (actor.role != Role.ADMIN and current.owner_id != actor.id)
                        ):
                            return
                        if (not original or original_clip) and (
                            current.version != captured_version or current.status not in READY
                        ):
                            return
                        if expected_version is not None and (
                            current.version != expected_version
                            or current.approved_version != expected_version
                        ):
                            return
                    chunk = stream.read(min(65536, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    yield chunk

        media_type = (
            "video/mp4"
            if original_clip
            else job.review_report["media_type"]
            if not original
            else (
                "audio/mpeg"
                if (job.source_extension == ".mp3" or not job.media_metadata.get("video_codec"))
                else "video/quicktime"
                if job.source_extension == ".mov"
                else "video/mp4"
            )
        )
        headers = {
            "Accept-Ranges": "bytes",
            "Content-Length": str(end - start + 1),
            "Cache-Control": "private, no-store",
            "Content-Disposition": "inline",
            "X-Content-Type-Options": "nosniff",
        }
        if partial:
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        if attachment:
            extension = (
                (
                    job.source_extension
                    or (".mp4" if job.media_metadata.get("video_codec") else ".mp3")
                )
                if original
                else (".mp3" if media_type == "audio/mpeg" else ".mp4")
            )
            headers["Content-Disposition"] = (
                f'attachment; filename="{"original" if original else "reporterswatch"}-'
                f'{job.id}-v{captured_version}{extension}"'
            )
        response = TemporaryPreviewResponse(
            content(),
            status_code=206 if partial else 200,
            media_type=media_type,
            headers=headers,
            directory=directory,
            after_cleanup=after_cleanup,
        )
        handed_off = True
        return response
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "Materiał jest chwilowo niedostępny.") from None
    finally:
        if directory is not None and not handed_off:
            shutil.rmtree(directory)
