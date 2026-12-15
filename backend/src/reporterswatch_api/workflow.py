"""One API process plus database CAS/row locks; immutable binary versions stay gated."""

import threading
from datetime import datetime

from .schemas import Statistics

_LOCKS = {}
_LOCKS_GUARD = threading.Lock()


def job_lock(job_id):
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(str(job_id), threading.Lock())


def statistics(job):
    report = job.review_report or {}
    events = report.get("events", [])
    counts = {
        kind: sum(event.get("kind") == kind for event in events)
        for kind in ("FACE", "PLATE", "TEXT", "AUDIO_PII", "VOICE")
    }
    elapsed = None
    history = job.status_history or []
    processing = [index for index, row in enumerate(history) if row["status"] == "PROCESSING"]
    if processing:
        index = processing[-1]
        final = next(
            (
                row
                for row in history[index + 1 :]
                if row["status"] in ("IN_REVIEW", "FAILED", "SAFE_BLOCKED", "EXPIRED")
            ),
            None,
        )
        if final:
            elapsed = max(
                0,
                round(
                    (
                        datetime.fromisoformat(final["at"])
                        - datetime.fromisoformat(history[index]["at"])
                    ).total_seconds()
                    * 1000
                ),
            )
    return Statistics(
        face_count=counts["FACE"],
        plate_count=counts["PLATE"],
        text_count=counts["TEXT"],
        audio_pii_count=counts["AUDIO_PII"],
        voice_count=counts["VOICE"],
        processing_ms=elapsed,
    )
