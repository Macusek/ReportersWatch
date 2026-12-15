"""Server gates for corrections, approval and independent MFA recovery."""

import hashlib
import hmac
import time

import pyotp
from fastapi import HTTPException
from media_core.corrections import fits
from media_core.diagnostics import MediaErrorCode
from media_core.models import is_fail_safe_mask
from sqlalchemy import select, update

from .auth import LOGIN_LOCK, audit
from .diagnostics import MediaRequestError, require_protected_draft
from .lifecycle import expired, transition
from .models import JobStatus, LoginThrottle, MediaJob, Role, User
from .preview import READY, require_review
from .security import decrypt_totp, key_bytes, token_hash


def current_job(db, job_id, actor=None):
    job = db.scalar(
        select(MediaJob)
        .where(MediaJob.id == job_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if job is None:
        raise HTTPException(404, "Zadanie jest niedostępne.")
    if actor is not None and actor.role == Role.EDITOR and job.owner_id != actor.id:
        raise HTTPException(404, "Zadanie jest niedostępne.")
    if expired(job) or job.status == JobStatus.EXPIRED:
        raise HTTPException(410, "Termin retencji upłynął.")
    return job


def correct(db, job, payload, actor, *, manual_verifications=()):
    require_review(job)
    if job.version != payload.version:
        raise HTTPException(409, "Wersja zadania uległa zmianie.")
    report = job.review_report
    width, height = report.get("width"), report.get("height")
    if width is None or height is None:
        raise HTTPException(422, "Korekty obrazu wymagają materiału wideo.")
    events = {event["id"]: event for event in report["events"]}
    old = {mask["id"]: mask for mask in job.mask_corrections or []}
    tracks = {}
    for event in events.values():
        if event.get("track_id"):
            tracks.setdefault(event["track_id"], []).append(event)
    ids = set()
    targets = set()
    for mask in payload.masks:
        if mask.id in ids or mask.end_ms > report["duration_ms"] or not fits(mask, width, height):
            raise HTTPException(
                422, "Korekta jest poza zakresem materiału lub ma zduplikowany identyfikator."
            )
        ids.add(mask.id)
        if mask.event_id:
            target = events.get(mask.event_id, {})
            if target.get("is_fail_safe") or is_fail_safe_mask(
                mask.event_id, target.get("adapter")
            ):
                raise MediaRequestError(422, MediaErrorCode.FAIL_SAFE_MASK_PROTECTED)
            if mask.event_id in targets:
                raise HTTPException(422, "Jedno zdarzenie nie może mieć dwóch korekt.")
            targets.add(mask.event_id)
            if (
                mask.event_id not in events
                and old.get(mask.id, {}).get("event_id") != mask.event_id
            ):
                raise HTTPException(422, "Nieznane zdarzenie korekty.")
            if mask.event_id in events and events[mask.event_id]["kind"] not in (
                "FACE",
                "PLATE",
                "TEXT",
            ):
                raise HTTPException(422, "To zdarzenie nie jest maską obrazu.")
        if mask.track_id:
            source = tracks.get(mask.track_id, [])
            if is_fail_safe_mask(mask.track_id) or any(
                item.get("is_fail_safe") or is_fail_safe_mask(item["id"], item.get("adapter"))
                for item in source
            ):
                raise MediaRequestError(422, MediaErrorCode.FAIL_SAFE_MASK_PROTECTED)
            if (
                mask.track_id in targets
                or not source
                and old.get(mask.id, {}).get("track_id") != mask.track_id
                or any(item["kind"] not in ("FACE", "PLATE", "TEXT") for item in source)
                or mask.track_id.startswith("correction-")
            ):
                raise HTTPException(422, "Nieprawidłowa ścieżka maski.")
            targets.add(mask.track_id)
    now_version = job.version
    result = db.execute(
        update(MediaJob)
        .where(MediaJob.id == job.id, MediaJob.version == now_version, MediaJob.status.in_(READY))
        .values(
            version=now_version + 1,
            approved_version=None,
            draft_object_key=None,
            review_report=None,
            mask_corrections=[mask.model_dump(mode="json") for mask in payload.masks],
            manual_verifications=(
                [
                    *(job.manual_verifications or []),
                    *(item.model_dump(mode="json") for item in manual_verifications),
                ]
                if manual_verifications
                else job.manual_verifications
            ),
        )
    )
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "Wersja zadania uległa zmianie.")
    db.refresh(job)
    transition(job, JobStatus.QUEUED)
    audit(
        db,
        "CORRECTION",
        "QUEUED",
        actor,
        job.id,
        details={"version": job.version, "mask_count": len(payload.masks)},
    )
    db.commit()
    return job


def approve(db, job, payload, actor):
    require_review(job)
    require_protected_draft(job)
    if job.version != payload.version or job.status != JobStatus.IN_REVIEW:
        raise HTTPException(409, "Wynik nie jest bieżącą wersją do akceptacji.")
    result = db.execute(
        update(MediaJob)
        .where(
            MediaJob.id == job.id,
            MediaJob.version == payload.version,
            MediaJob.status == JobStatus.IN_REVIEW,
        )
        .values(approved_version=payload.version)
    )
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "Wersja zadania uległa zmianie.")
    db.refresh(job)
    transition(job, JobStatus.APPROVED)
    audit(db, "APPROVAL", "SUCCESS", actor, job.id, details={"version": job.version})
    db.commit()
    return job


def export_grant(db, job, version, actor):
    require_review(job)
    require_protected_draft(job)
    if (
        job.version != version
        or job.approved_version != version
        or job.status not in (JobStatus.APPROVED, JobStatus.EXPORTED)
    ):
        raise HTTPException(409, "Eksport wymaga akceptacji bieżącej wersji.")
    result = db.execute(
        update(MediaJob)
        .where(
            MediaJob.id == job.id,
            MediaJob.version == version,
            MediaJob.approved_version == version,
            MediaJob.status.in_((JobStatus.APPROVED, JobStatus.EXPORTED)),
        )
        .values(status=JobStatus.EXPORTED)
    )
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "Akceptacja jest nieaktualna.")
    db.refresh(job)
    transition(job, JobStatus.EXPORTED)
    audit(db, "EXPORT", "SUCCESS", actor, job.id, details={"version": version})
    db.commit()


def recovery_mfa(db, user, job, payload, settings, *, action="RECOVER"):
    now = int(time.time())
    key = key_bytes(settings)
    reason = payload.reason.get_secret_value()
    digest_scope = b"recovery-reason:" if action == "RECOVER" else b"uncertainty-preview-reason:"
    details = {
        "reason_digest": hmac.new(key, digest_scope + reason.encode(), hashlib.sha256).hexdigest(),
        "reason_length": len(reason),
    }
    bucket = token_hash("recover:" + str(user.id))
    with LOGIN_LOCK:
        attempt = db.get(LoginThrottle, bucket)
        if attempt and attempt.reset_epoch > now and attempt.failures >= 5:
            audit(db, action, "RATE_DENIED", user.id, job.id, details=details)
            db.commit()
            raise HTTPException(429, "Za dużo prób MFA. Spróbuj ponownie później.")
        counter = None
        try:
            totp = pyotp.TOTP(decrypt_totp(user.totp_ciphertext, key))
            supplied = payload.totp.get_secret_value()
            for step in (now // 30, now // 30 - 1, now // 30 + 1):
                if hmac.compare_digest(totp.at(step * 30).encode(), supplied.encode()):
                    counter = step
                    break
        except Exception:
            counter = None
        accepted = False
        if counter is not None:
            result = db.execute(
                update(User)
                .where(
                    User.id == user.id,
                    User.active.is_(True),
                    User.mfa_enabled.is_(True),
                    User.last_totp_counter < counter,
                )
                .values(last_totp_counter=counter)
            )
            accepted = result.rowcount == 1
        if not accepted:
            if attempt is None:
                db.add(LoginThrottle(bucket=bucket, failures=1, reset_epoch=now + 300))
            elif attempt.reset_epoch <= now:
                attempt.failures = 1
                attempt.reset_epoch = now + 300
            else:
                attempt.failures += 1
            audit(db, action, "MFA_DENIED", user.id, job.id, details=details)
            db.commit()
            raise HTTPException(401, "Nieprawidłowy lub wykorzystany kod MFA.")
        audit(db, f"{action}_MFA", "SUCCESS", user.id, job.id, details=details)
        db.commit()
    return details
