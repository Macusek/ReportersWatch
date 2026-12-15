"""Transient, allowlisted diagnostics. PostgreSQL remains the source of job state."""

import json
import logging
from datetime import UTC, datetime, timedelta

from media_core.stages import Stage
from pydantic import BaseModel, ValidationError
from redis.exceptions import RedisError
from rq import Worker

from .queueing import redis_connection

WORKER_NAME = "reporterswatch-offline"
READINESS_KEY = "rw:offline:adapters"
FEATURES = ("FACE", "TEXT", "VOICE")
log = logging.getLogger("reporterswatch.worker")


class AdapterReadiness(BaseModel):
    worker_ready: bool = False
    FACE: bool = False
    TEXT: bool = False
    VOICE: bool = False


class JobStage(BaseModel):
    name: Stage
    at: datetime


def worker_alive(connection) -> bool:
    worker = Worker.find_by_key(f"rq:worker:{WORKER_NAME}", connection=connection)
    return bool(
        worker
        and worker.last_heartbeat
        and worker.last_heartbeat.replace(tzinfo=UTC) > datetime.now(UTC) - timedelta(seconds=90)
    )


def readiness(settings) -> AdapterReadiness:
    try:
        with redis_connection(settings) as connection:
            data = connection.get(READINESS_KEY)
            if data and worker_alive(connection):
                return AdapterReadiness.model_validate_json(data)
    except (RedisError, ValidationError, ValueError):
        pass
    return AdapterReadiness()


def job_stage(settings, job) -> JobStage | None:
    try:
        with redis_connection(settings) as connection:
            data = connection.get(stage_key(job.id, job.version))
            return JobStage.model_validate_json(data) if data else None
    except (RedisError, ValidationError):
        return None


def stage_key(job_id, version: int) -> str:
    return f"rw:offline:stage:{job_id}:{version}"


def log_record(job_id, event: str, **fields) -> None:
    log.info(json.dumps({"event": event, "job_id": str(job_id), **fields}, separators=(",", ":")))


def stage_sink(settings, job_id, version: int):
    key = stage_key(job_id, version)

    def record(name: Stage, adapter: str, elapsed: float | None) -> None:
        if elapsed is None:
            log_record(job_id, "stage_start", stage=name, adapter=adapter)
            try:
                state = JobStage(name=name, at=datetime.now(UTC))
                with redis_connection(settings) as connection:
                    connection.set(key, state.model_dump_json(), ex=settings.worker_timeout_seconds)
            except RedisError:
                pass
        else:
            log_record(
                job_id, "stage_end", stage=name, adapter=adapter, duration_ms=round(elapsed * 1000)
            )

    return record
