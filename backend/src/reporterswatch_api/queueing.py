"""RQ carries only a canonical UUID; database owns lifecycle and review data."""

from uuid import uuid4

from redis import Redis
from rq import Queue
from rq.job import Job
from rq.serializers import JSONSerializer

from .config import Settings
from .storage import canonical_uuid

QUEUE_NAME = "reporterswatch-offline"


class RestrictedJob(Job):
    def restore(self, raw_data):
        result = super().restore(raw_data)
        # Never execute callbacks or webhooks selected by arbitrary queue JSON.
        self._success_callback_name = None
        self._failure_callback_name = "reporterswatch_api.worker.rq_failure"
        self._stopped_callback_name = "reporterswatch_api.worker.rq_stopped"
        self.webhooks = []
        self.retries_left = 0
        return result

    def _execute(self):
        if self.func_name != "reporterswatch_api.worker.process_job":
            raise ValueError("Queue job rejected")
        if self._instance is not None or len(self.args) != 1 or self.kwargs:
            raise ValueError("Queue job rejected")
        job_id = canonical_uuid(self.args[0])
        from .worker import process_job

        return process_job(job_id)


def redis_connection(settings: Settings) -> Redis:
    return Redis.from_url(
        settings.redis_url.get_secret_value(),
        socket_connect_timeout=3,
        socket_timeout=5,
        decode_responses=False,
    )


def offline_queue(settings: Settings) -> Queue:
    return Queue(
        QUEUE_NAME,
        connection=redis_connection(settings),
        serializer=JSONSerializer,
        job_class=RestrictedJob,
        default_timeout=settings.worker_timeout_seconds,
    )


def enqueue_job(settings: Settings, job_id: str) -> str:
    from rq.job import Callback

    job_id = canonical_uuid(job_id)
    execution_id = str(uuid4())
    offline_queue(settings).enqueue_call(
        "reporterswatch_api.worker.process_job",
        args=(job_id,),
        job_id=execution_id,
        description=job_id,
        result_ttl=0,
        failure_ttl=0,
        on_failure=Callback("reporterswatch_api.worker.rq_failure"),
        on_stopped=Callback("reporterswatch_api.worker.rq_stopped"),
    )
    return execution_id
