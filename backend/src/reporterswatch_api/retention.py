"""Small local beta sweeper; access deadlines never depend on this scheduler."""

import shutil
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import audit
from .database import create_database
from .importer import verified_tmpfs
from .lifecycle import transition
from .models import JobStatus, MediaJob, RetentionPolicy
from .storage import canonical_uuid


def retention_seconds(db: Session, default: int = 86400) -> int:
    policy = db.get(RetentionPolicy, 1)
    if policy is None:
        if db.get_bind().dialect.name == "postgresql":
            from sqlalchemy.dialects.postgresql import insert
        else:
            from sqlalchemy.dialects.sqlite import insert
        db.execute(
            insert(RetentionPolicy)
            .values(id=1, seconds=default)
            .on_conflict_do_nothing(index_elements=["id"])
        )
        policy = db.get(RetentionPolicy, 1)
    return policy.seconds


def sweep_expired(settings, safety_check=verified_tmpfs):
    if settings.env != "test" and safety_check is not verified_tmpfs:
        raise ValueError("Unsafe buffer override")
    engine = create_database(settings)
    try:
        with Session(engine) as db:
            jobs = db.scalars(
                select(MediaJob)
                .where(MediaJob.expires_at <= datetime.now(UTC))
                .with_for_update(skip_locked=True)
            ).all()
            for job in jobs:
                job_id = canonical_uuid(str(job.id))
                failed = False
                files = [
                    settings.storage_dir / f"{job_id}.rwenc",
                    settings.storage_dir / "originals" / f"{job_id}.rwenc",
                ]
                files += list((settings.storage_dir / "drafts").glob(f"{job_id}-v*.rwenc"))
                for path in files:
                    try:
                        if path.parent.resolve() not in (
                            settings.storage_dir.resolve(),
                            (settings.storage_dir / "originals").resolve(),
                            (settings.storage_dir / "drafts").resolve(),
                        ):
                            raise OSError("Unsafe storage")
                        path.unlink(missing_ok=True)
                    except OSError:
                        failed = True
                if safety_check(settings.temp_dir):
                    for pattern in (f"work-{job_id}", f"preview-{job_id}-*", f"recover-{job_id}-*"):
                        for directory in settings.temp_dir.glob(pattern):
                            try:
                                if (
                                    directory.is_symlink()
                                    or settings.temp_dir.resolve()
                                    not in directory.resolve().parents
                                ):
                                    raise OSError("Unsafe buffer")
                                shutil.rmtree(directory)
                            except OSError:
                                failed = True
                else:
                    failed = True
                if job.status != JobStatus.EXPIRED:
                    transition(job, JobStatus.EXPIRED)
                job.approved_version = None
                job.display_name = None
                job.manual_verifications = None
                job.draft_object_key = None
                job.review_report = None
                job.mask_corrections = []
                previous_error = job.processing_error
                job.processing_error = (
                    "Retencja: nie udało się usunąć wszystkich danych." if failed else None
                )
                if (failed and previous_error != job.processing_error) or (
                    not failed
                    and (previous_error is not None or job.encrypted_object_key is not None)
                ):
                    audit(
                        db, "RETENTION_DELETE", "FAILED" if failed else "SUCCESS", object_id=job.id
                    )
                if not failed:
                    job.encrypted_object_key = None
            db.commit()
    finally:
        engine.dispose()
