"""Single offline worker. No raw media, paths or review payload goes through Redis."""

import logging
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from uuid import UUID

from media_core.diagnostics import MediaErrorCode
from media_core.models import ProcessingRequest, ReviewReport
from media_core.stages import Stage, observer, stage
from rq import Worker
from rq.serializers import JSONSerializer
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .auth import audit
from .config import Settings
from .database import create_database
from .importer import verified_tmpfs
from .lifecycle import expired, status_entry, transition
from .models import JobStatus, MediaJob
from .queueing import RestrictedJob, offline_queue, redis_connection
from .security import decrypt_verified, encrypt_original, key_bytes
from .storage import canonical_uuid, object_path
from .worker_status import (
    READINESS_KEY,
    WORKER_NAME,
    AdapterReadiness,
    log_record,
    stage_sink,
    worker_alive,
)


def work_directory(settings: Settings, job_id: str) -> Path:
    job_id = canonical_uuid(job_id)
    base = settings.temp_dir.resolve(strict=True)
    target = base / f"work-{job_id}"
    if target.is_symlink() or base not in target.resolve().parents:
        raise ValueError("Unsafe temporary directory")
    return target


def clean_work(settings: Settings, job_id: str, safety_check=verified_tmpfs):
    if not safety_check(settings.temp_dir):
        raise ValueError("Safe temporary buffer unavailable")
    target = work_directory(settings, job_id)
    if target.exists():
        shutil.rmtree(target)


def mark_failed(job_id: str, settings: Settings | None = None, safety_check=verified_tmpfs):
    settings = settings or Settings()
    if settings.env != "test" and safety_check is not verified_tmpfs:
        raise ValueError("Buffer override is available only in tests")
    job_id = canonical_uuid(job_id)
    engine = create_database(settings)
    try:
        with Session(engine) as db:
            job = db.get(MediaJob, UUID(job_id))
            if job is not None and job.status in (JobStatus.QUEUED, JobStatus.PROCESSING):
                transition(
                    job, JobStatus.FAILED, "Przetwarzanie przerwane lub przekroczono limit czasu."
                )
                job.draft_object_key = None
                job.review_report = None
                draft = settings.storage_dir / "drafts" / f"{job_id}-v{job.version}.rwenc"
                draft.unlink(missing_ok=True)
                audit(db, "PROCESSING", "FAILED", object_id=job.id)
                db.commit()
    finally:
        engine.dispose()
    clean_work(settings, job_id, safety_check)


def rq_failure(job, connection, *exc_info):
    try:
        if len(job.args) == 1 and not job.kwargs:
            mark_failed(canonical_uuid(job.args[0]))
    except Exception:
        # Never return a raw database/path exception to RQ's Redis traceback storage.
        logging.getLogger("reporterswatch.worker").error("Worker cleanup failed")


def rq_stopped(job, connection):
    rq_failure(job, connection)


def process_job(job_id: str) -> None:
    run_job(job_id, Settings())
    return None


def run_job(
    job_id: str,
    settings: Settings,
    processor=None,
    safety_check: Callable[[Path], bool] = verified_tmpfs,
) -> None:
    job_id = canonical_uuid(job_id)
    if settings.env != "test" and safety_check is not verified_tmpfs:
        raise ValueError("Buffer override is available only in tests")
    engine = create_database(settings)
    target = None
    encrypted = None
    saved = False
    try:
        with Session(engine) as db:
            job = db.get(MediaJob, UUID(job_id))
            if job is None or job.status != JobStatus.QUEUED:
                return
            if expired(job):
                transition(job, JobStatus.EXPIRED, "Termin retencji upłynął przed przetwarzaniem.")
                db.commit()
                return
            history = [*(job.status_history or []), status_entry(JobStatus.PROCESSING)]
            claimed = db.execute(
                update(MediaJob)
                .where(MediaJob.id == job.id, MediaJob.status == JobStatus.QUEUED)
                .values(status=JobStatus.PROCESSING, status_history=history, processing_error=None)
            )
            db.commit()
            if claimed.rowcount != 1:
                return
            db.refresh(job)
            observation = observer.set(
                stage_sink(settings, job_id, job.version) if processor is None else None
            )
            try:
                if not safety_check(settings.temp_dir):
                    raise ValueError("Safe temporary buffer unavailable")
                target = work_directory(settings, job_id)
                if target.exists():
                    raise ValueError("Previous temporary buffer requires cleanup")
                target.mkdir(mode=0o700)
                source = target / (
                    "source.mp4" if job.media_metadata.get("video_codec") else "source.mp3"
                )
                with stage(Stage.PREPARE, "aes-256-gcm"):
                    decrypt_verified(
                        object_path(settings, job), source, key_bytes(settings), job_id
                    )
                if processor is None:
                    processor = configured_processor(settings)
                result = processor.process(
                    ProcessingRequest(
                        job_id=job.id,
                        source=source,
                        output_dir=target,
                        face_enabled="FACE" in job.selected_features,
                        text_enabled="TEXT" in job.selected_features,
                        voice_enabled="VOICE" in job.selected_features,
                        audio_pii_enabled="VOICE" in job.selected_features,
                        version=job.version,
                        reporter_profile_id=job.reporter_profile_id,
                        mask_corrections=tuple(job.mask_corrections or []),
                        manual_verifications=tuple(job.manual_verifications or []),
                    )
                )
                if result.job_id != job.id:
                    raise ValueError("Processor job mismatch")
                job = db.scalar(
                    select(MediaJob)
                    .where(MediaJob.id == job.id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
                if job.status != JobStatus.PROCESSING:
                    return
                if expired(job):
                    transition(
                        job, JobStatus.EXPIRED, "Termin retencji upłynął podczas przetwarzania."
                    )
                elif result.status != "IN_REVIEW":
                    status = (
                        JobStatus.SAFE_BLOCKED
                        if result.status == "SAFE_BLOCKED"
                        else JobStatus.FAILED
                    )
                    transition(
                        job,
                        status,
                        (result.error_code or MediaErrorCode.OFFLINE_PROCESSING_FAILED).value,
                    )
                else:
                    report = ReviewReport.model_validate(result.review)
                    output = result.output_path
                    if (
                        output is None
                        or output.is_symlink()
                        or target not in output.resolve().parents
                        or output.resolve() == source.resolve()
                    ):
                        raise ValueError("Invalid processor output")
                    draft_dir = settings.storage_dir / "drafts"
                    draft_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
                    encrypted = draft_dir / f"{job_id}-v{job.version}.rwenc"
                    with stage(Stage.STORE, "aes-256-gcm"):
                        encrypt_original(
                            output, encrypted, key_bytes(settings), f"{job_id}:{job.version}"
                        )
                    if expired(job):
                        raise ValueError("Retention expired while encrypting draft")
                    job.draft_object_key = f"drafts/{encrypted.name}"
                    job.review_report = report.model_dump(mode="json")
                    transition(job, JobStatus.IN_REVIEW)
                audit(db, "PROCESSING", job.status.value, object_id=job.id)
                db.commit()
                saved = job.status == JobStatus.IN_REVIEW
                log_record(job_id, "job_end", status=job.status.value, code=result.error_code)
            except Exception:
                db.rollback()
                job = db.get(MediaJob, UUID(job_id))
                if job is not None and job.status == JobStatus.PROCESSING:
                    transition(
                        job,
                        JobStatus.FAILED,
                        "Przetwarzanie nie powiodło się. Wynik jest zablokowany.",
                    )
                    job.draft_object_key = None
                    job.review_report = None
                    audit(db, "PROCESSING", "FAILED", object_id=job.id)
                    db.commit()
                    log_record(job_id, "job_end", status="FAILED", code="OFFLINE_PROCESSING_FAILED")
            finally:
                observer.reset(observation)
    finally:
        try:
            if encrypted is not None and not saved:
                encrypted.unlink(missing_ok=True)
            if target is not None:
                try:
                    clean_work(settings, job_id, safety_check)
                except Exception:
                    with Session(engine) as cleanup_db:
                        current = cleanup_db.get(MediaJob, UUID(job_id))
                        if current is not None:
                            transition(
                                current,
                                JobStatus.FAILED,
                                "Nie usunięto bufora. Podgląd jest zablokowany.",
                            )
                            current.draft_object_key = None
                            current.review_report = None
                            audit(cleanup_db, "PROCESSING_CLEANUP", "FAILED", object_id=current.id)
                            cleanup_db.commit()
                    if encrypted is not None:
                        encrypted.unlink(missing_ok=True)
                    raise RuntimeError("Offline cleanup failed") from None
        finally:
            engine.dispose()


class SafeWorker(Worker):
    def handle_exception(self, job, *exc_info):
        self.log.error("Offline job failed: %s", job.id)

    def handle_job_failure(
        self, job, queue, started_job_registry=None, exc_string="", execution=None
    ):
        rq_failure(job, self.connection)
        return super().handle_job_failure(
            job, queue, started_job_registry, "Offline processing failed", execution
        )


def configured_processor(settings: Settings):
    from media_core.pipeline import OfflineMediaProcessor

    if not settings.local_models_enabled:
        return OfflineMediaProcessor()
    from media_core.detectors import YuNetFaceDetector
    from media_core.local_asr import FasterWhisperASR
    from media_core.local_ocr import TesseractOCR

    return OfflineMediaProcessor(
        face_detector=YuNetFaceDetector(settings.face_model_path),
        ocr_adapter=TesseractOCR(native=True),
        asr_adapter=FasterWhisperASR(settings.asr_model_dir, settings.asr_cpu_threads),
    )


def healthy() -> bool:
    try:
        settings = Settings()
        with redis_connection(settings) as connection:
            return worker_alive(connection)
    except Exception:
        return False


def check_adapters(settings: Settings) -> AdapterReadiness:
    state = AdapterReadiness(worker_ready=True)
    if settings.local_models_enabled:
        processor = configured_processor(settings)
        for feature, check in (
            ("FACE", processor.face_detector.check_available),
            ("TEXT", processor.ocr_adapter.check_available),
            ("VOICE", processor.asr_adapter.verify_inference),
        ):
            try:
                check()
            except Exception:
                continue
            setattr(state, feature, True)
        processor.ocr_adapter.close()
    return state


def main():
    if "--healthcheck" in sys.argv:
        raise SystemExit(0 if healthy() else 1)
    settings = Settings()
    if "--check-adapters" in sys.argv:
        print(check_adapters(settings).model_dump_json())
        return
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    # Prevent any dependency traceback/DSN/path logging; only safe worker records are emitted.
    logging.getLogger("rq").disabled = True
    logging.getLogger("reporterswatch.worker").setLevel(logging.INFO)
    # Do not initialize native inference threads in the process RQ uses to fork jobs.
    try:
        check = subprocess.run(
            [sys.executable, "-m", "reporterswatch_api.worker", "--check-adapters"],
            capture_output=True,
            timeout=30,
            check=True,
        )
        readiness = AdapterReadiness.model_validate_json(check.stdout)
    except Exception:
        readiness = AdapterReadiness(worker_ready=True)
    with redis_connection(settings) as connection:
        connection.set(READINESS_KEY, readiness.model_dump_json())
    log_record(None, "adapter_readiness", **readiness.model_dump())
    worker = SafeWorker(
        [offline_queue(settings)],
        connection=redis_connection(settings),
        name=WORKER_NAME,
        job_class=RestrictedJob,
        serializer=JSONSerializer,
        worker_ttl=60,
        job_monitoring_interval=10,
        log_job_description=False,
    )
    try:
        worker.work(logging_level="CRITICAL", with_scheduler=False)
    except Exception:
        logging.getLogger("reporterswatch.worker").critical("Offline worker unavailable")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
