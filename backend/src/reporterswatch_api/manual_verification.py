"""Version-bound authorization for a short visual review of unresolved frames."""

import hashlib
import hmac
import time
from dataclasses import dataclass

from fastapi import HTTPException
from media_core.corrections import fits
from media_core.models import ManualVerification, is_fail_safe_mask
from pydantic import ValidationError

from .diagnostics import require_protected_draft
from .preview import require_review
from .security import key_bytes, token_hash

MAX_CLIP_MS = 30_000
RECEIPT_SECONDS = 300


def validate_scope(job, payload) -> None:
    require_review(job)
    require_protected_draft(job)
    if job.version != payload.version:
        raise HTTPException(409, "Wersja zadania uległa zmianie.")
    start, end = payload.start_ms, payload.end_ms
    if not 0 < end - start <= MAX_CLIP_MS or end > job.review_report["duration_ms"]:
        raise HTTPException(422, "Wybierz przedział od 1 ms do 30 sekund w granicach materiału.")
    covered = start
    for event in sorted(job.review_report["events"], key=lambda item: item["start_ms"]):
        if not (event.get("is_fail_safe") and is_fail_safe_mask(event["id"], event.get("adapter"))):
            continue
        if event["start_ms"] > covered:
            break
        covered = max(covered, event["end_ms"])
        if covered >= end:
            return
    raise HTTPException(409, "Przedział nie jest w całości objęty aktualną maską bezpieczeństwa.")


def signature(settings, job, payload, session_token, deadline: int) -> str:
    message = (
        f"uncertainty:v1:{job.id}:{payload.version}:{payload.start_ms}:{payload.end_ms}:"
        f"{token_hash(session_token)}:{deadline}"
    )
    return hmac.new(key_bytes(settings), message.encode(), hashlib.sha256).hexdigest()


def make_receipt(settings, job, payload, session_token) -> str:
    deadline = int(time.time()) + RECEIPT_SECONDS
    return f"{deadline}.{signature(settings, job, payload, session_token, deadline)}"


@dataclass(frozen=True)
class Scope:
    version: int
    start_ms: int
    end_ms: int


def verify_receipt(settings, job, scope, receipt, session_token) -> None:
    epoch, _, digest = receipt.partition(".")
    if not epoch.isascii() or not epoch.isdecimal() or len(epoch) > 12:
        raise HTTPException(403, "Wymagany aktualny chroniony podgląd tego przedziału.")
    deadline = int(epoch)
    if not int(time.time()) < deadline <= int(
        time.time()
    ) + RECEIPT_SECONDS or not hmac.compare_digest(
        digest.encode(), signature(settings, job, scope, session_token, deadline).encode()
    ):
        raise HTTPException(403, "Wymagany aktualny chroniony podgląd tego przedziału.")


def validate_decision(
    settings,
    job,
    payload,
    session_token,
    *,
    version=None,
    staged=(),
) -> ManualVerification:
    scope = Scope(version or payload.version, payload.start_ms, payload.end_ms)
    validate_scope(job, scope)
    grant = scope
    if version is not None:
        grant = Scope(version, payload.grant_start_ms, payload.grant_end_ms)
        if grant.start_ms > scope.start_ms or scope.end_ms > grant.end_ms:
            raise HTTPException(403, "Korekta wykracza poza autoryzowany podgląd.")
    verify_receipt(settings, job, grant, payload.receipt, session_token)
    previous = [*(job.manual_verifications or []), *(item.model_dump() for item in staged)]
    if len(previous) >= 40 or any(
        old["start_ms"] < payload.end_ms and payload.start_ms < old["end_ms"] for old in previous
    ):
        raise HTTPException(
            409, "Przedział nachodzi na wcześniejszą decyzję lub osiągnięto limit decyzji."
        )
    width, height = job.review_report.get("width"), job.review_report.get("height")
    if (
        not width
        or not height
        or bool(payload.boxes or payload.timed_boxes) != (payload.decision == "replace")
        or any(box.x + box.width > width or box.y + box.height > height for box in payload.boxes)
        or any(not fits(mask, width, height) for mask in payload.timed_boxes)
    ):
        raise HTTPException(422, "Sprawdź zakres i obszary masek zastępczych.")
    try:
        return ManualVerification(
            start_ms=payload.start_ms,
            end_ms=payload.end_ms,
            boxes=tuple(payload.boxes),
            timed_boxes=tuple(payload.timed_boxes),
        )
    except ValidationError:
        raise HTTPException(422, "Maski czasowe muszą pokrywać cały wybrany przedział.") from None


def justification(payload) -> str:
    reason = payload.get_secret_value().strip()
    if len(reason) < 10:
        raise HTTPException(422, "Uzasadnienie musi zawierać co najmniej 10 znaków.")
    return reason
