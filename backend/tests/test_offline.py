"""S3 queue, worker and draft isolation regressions; only synthetic fixtures."""

import os
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from media_core.models import AdapterInfo, ProcessingResult, ReviewEvent, ReviewReport
from redis import Redis
from rq.job import Job
from rq.serializers import JSONSerializer
from sqlalchemy.orm import Session
from test_auth_import import ROOT, sign_in, upload
from test_auth_import import api as api

from reporterswatch_api.main import create_app
from reporterswatch_api.models import JobStatus, MediaJob
from reporterswatch_api.queueing import RestrictedJob, enqueue_job, offline_queue
from reporterswatch_api.storage import object_path
from reporterswatch_api.worker import run_job


class SyntheticProcessor:
    def process(self, request):
        output = request.output_dir / "masked.mp4"
        output.write_bytes(b"synthetic-draft-only-bytes")
        return ProcessingResult(
            job_id=request.job_id,
            status="IN_REVIEW",
            output_path=output,
            reason="synthetic diagnostic",
            review=ReviewReport(
                duration_ms=1000,
                width=1280,
                height=720,
                media_type="video/mp4",
                warning="synthetic diagnostic; no production guarantee",
                events=(
                    ReviewEvent(
                        id="mask-1",
                        kind="FACE",
                        start_ms=0,
                        end_ms=1000,
                        is_placeholder=True,
                        adapter="synthetic-test",
                    ),
                ),
                adapters=(
                    AdapterInfo(name="synthetic-test", modality="image", is_placeholder=True),
                ),
            ),
        )


def accepted(api, name="synthetic.mp4", features=("FACE",)):
    client, app, _ = api
    response = upload(
        client, sign_in(api), name, (ROOT / "demo_data" / name).read_bytes(), features
    )
    assert response.status_code == 201, response.text
    return UUID(response.json()["id"])


def process(api, job_id, processor=None):
    _, app, _ = api
    run_job(
        str(job_id),
        app.state.settings,
        processor=processor or SyntheticProcessor(),
        safety_check=lambda _: True,
    )


def test_lifecycle_encryption_review_preview_and_idempotent_worker(api):
    client, app, _ = api
    job_id = accepted(api)
    queued = client.get(f"/jobs/{job_id}").json()
    assert queued["status"] == "QUEUED" and queued["preview_available"] is False
    assert client.get(f"/jobs/{job_id}/review").status_code == 409
    assert client.get(f"/jobs/{job_id}/preview").status_code == 409
    process(api, job_id)
    current = client.get(f"/jobs/{job_id}").json()
    assert current["status"] == "IN_REVIEW" and current["preview_available"]
    assert [row["status"] for row in current["status_history"]] == [
        "NEW",
        "VALIDATING",
        "QUEUED",
        "PROCESSING",
        "IN_REVIEW",
    ]
    times = [row["at"] for row in current["status_history"]]
    assert times == sorted(times)
    review = client.get(f"/jobs/{job_id}/review")
    assert review.status_code == 200
    assert review.json()["preview_url"] == f"/jobs/{job_id}/preview"
    assert review.json()["events"][0]["is_placeholder"] is True
    assert "source" not in review.json() and "transcript" not in review.text
    preview = client.get(f"/jobs/{job_id}/preview")
    assert preview.content == b"synthetic-draft-only-bytes"
    assert preview.headers["content-disposition"] == "inline"
    assert preview.headers["content-type"] == "video/mp4"
    assert "no-store" in preview.headers["cache-control"]
    assert "private" in preview.headers["cache-control"]
    assert list(app.state.settings.temp_dir.iterdir()) == []
    with Session(app.state.engine) as db:
        job = db.get(MediaJob, job_id)
        assert job.encrypted_object_key.startswith("originals/")
        assert job.draft_object_key.startswith("drafts/")
        assert object_path(app.state.settings, job) != object_path(app.state.settings, job, True)
        encrypted = object_path(app.state.settings, job, True).read_bytes()
        assert b"synthetic-draft-only-bytes" not in encrypted
        assert encrypted[:4] == b"RW01"
    # A duplicate UUID cannot replace an already completed draft.
    process(api, job_id)
    assert client.get(f"/jobs/{job_id}").json()["status_history"] == current["status_history"]
    assert {
        file.suffix for file in app.state.settings.storage_dir.rglob("*") if file.is_file()
    } == {".rwenc"}


@pytest.mark.parametrize(
    "header,expected,body",
    [
        ("bytes=0-8", 206, b"synthetic"),
        ("bytes=10-", 206, b"draft-only-bytes"),
        ("bytes=-5", 206, b"bytes"),
        ("bytes=0-999999", 206, b"synthetic-draft-only-bytes"),
        ("bytes=999-", 416, None),
        ("bytes=4-1", 416, None),
        ("bytes=0-1,4-5", 416, None),
        ("garbage", 416, None),
        ("bytes=-0", 416, None),
    ],
)
def test_preview_single_range_and_cleanup(api, header, expected, body):
    client, app, _ = api
    job_id = accepted(api)
    process(api, job_id)
    response = client.get(f"/jobs/{job_id}/preview", headers={"Range": header})
    assert response.status_code == expected, response.text
    if body is not None:
        assert response.content == body
        assert response.headers["accept-ranges"] == "bytes"
        assert len(body) == int(response.headers["content-length"])
    else:
        assert response.headers["content-range"].startswith("bytes */")
    assert list(app.state.settings.temp_dir.iterdir()) == []


def test_preview_review_auth_owner_expiry_missing_draft(api):
    client, app, _ = api
    job_id = accepted(api)
    process(api, job_id)
    client.cookies.clear()
    assert client.get(f"/jobs/{job_id}/preview").status_code == 401
    assert client.get(f"/jobs/{job_id}/review").status_code == 401
    sign_in(api, "other")
    assert client.get(f"/jobs/{job_id}/preview").status_code == 404
    assert client.get(f"/jobs/{job_id}/review").status_code == 404
    sign_in(api, "admin")
    assert client.get(f"/jobs/{job_id}/review").status_code == 200
    with Session(app.state.engine) as db:
        job = db.get(MediaJob, job_id)
        object_path(app.state.settings, job, True).unlink()
    assert client.get(f"/jobs/{job_id}/preview").status_code == 409
    with Session(app.state.engine) as db:
        job = db.get(MediaJob, job_id)
        job.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        job.created_at = datetime.now(UTC) - timedelta(days=1)
        db.commit()
    assert client.get(f"/jobs/{job_id}/review").status_code == 410
    assert client.get(f"/jobs/{job_id}/preview").status_code == 410
    assert client.get(f"/jobs/{job_id}").json()["preview_available"] is False


@pytest.mark.parametrize(
    "tamper", ["ciphertext", "tag", "header", "wrong-key", "draft-is-original"]
)
def test_draft_tamper_never_returns_plaintext(api, tamper):
    client, app, _ = api
    job_id = accepted(api)
    process(api, job_id)
    with Session(app.state.engine) as db:
        job = db.get(MediaJob, job_id)
        path = object_path(app.state.settings, job, True)
        data = bytearray(path.read_bytes())
        if tamper == "draft-is-original":
            path.write_bytes(object_path(app.state.settings, job).read_bytes())
        elif tamper == "wrong-key":
            import base64
            import secrets

            app.state.settings.encryption_key = __import__("pydantic").SecretStr(
                base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
            )
        else:
            index = {"header": 0, "ciphertext": 16, "tag": -1}[tamper]
            data[index] ^= 1
            path.write_bytes(data)
    response = client.get(f"/jobs/{job_id}/preview")
    assert response.status_code == 409
    assert b"synthetic-draft-only-bytes" not in response.content
    assert client.get(f"/jobs/{job_id}").json()["status"] == "SAFE_BLOCKED"
    assert list(app.state.settings.temp_dir.iterdir()) == []


def test_source_tamper_processing_failure_and_legacy_source_location(api):
    client, app, _ = api
    job_id = accepted(api)
    with Session(app.state.engine) as db:
        job = db.get(MediaJob, job_id)
        path = object_path(app.state.settings, job)
        legacy = app.state.settings.storage_dir / f"{job_id}.rwenc"
        path.rename(legacy)
        job.encrypted_object_key = legacy.name
        db.commit()
    process(api, job_id)
    assert client.get(f"/jobs/{job_id}").json()["status"] == "IN_REVIEW"
    # Another real import uses a distinct actor/code; its corrupt source cannot reach the processor.
    headers = sign_in(api, "other")
    response = upload(
        client, headers, "synthetic.mp4", (ROOT / "demo_data/synthetic.mp4").read_bytes()
    )
    other = UUID(response.json()["id"])
    with Session(app.state.engine) as db:
        job = db.get(MediaJob, other)
        path = object_path(app.state.settings, job)
        data = bytearray(path.read_bytes())
        data[-1] ^= 1
        path.write_bytes(data)
    process(api, other)
    value = client.get(f"/jobs/{other}").json()
    assert value["status"] == "FAILED" and value["preview_available"] is False
    assert client.get(f"/jobs/{other}/preview").status_code == 409
    assert not (app.state.settings.storage_dir / "drafts" / f"{other}-v1.rwenc").exists()
    assert list(app.state.settings.temp_dir.iterdir()) == []


def test_enqueue_after_commit_failure_is_visible_without_draft(api):
    client, app, _ = api
    headers = sign_in(api)

    def fail(settings, job_id):
        with Session(app.state.engine) as db:
            assert db.get(MediaJob, UUID(job_id)).status == JobStatus.QUEUED
        raise RuntimeError("private path or secret diagnostic")

    failing = create_app(app.state.settings, temp_safety_check=lambda _: True, enqueue=fail)
    with TestClient(failing) as other:
        other.cookies.update(client.cookies)
        response = upload(
            other, headers, "synthetic.mp4", (ROOT / "demo_data/synthetic.mp4").read_bytes()
        )
    assert response.status_code == 201
    value = response.json()
    assert value["status"] == "FAILED" and value["processing_error"]
    assert "private" not in response.text and not value["preview_available"]
    assert [item["status"] for item in value["status_history"]][-1] == "FAILED"
    assert not list(app.state.settings.storage_dir.glob("drafts/*.rwenc"))
    assert list(app.state.settings.temp_dir.iterdir()) == []


def test_queue_rejects_functions_paths_extra_args_and_callback_overrides(monkeypatch):
    called = []
    monkeypatch.setattr(
        "reporterswatch_api.worker.process_job", lambda job_id: called.append(job_id)
    )
    valid = str(uuid4())
    job = RestrictedJob(connection=Redis(), serializer=JSONSerializer)
    for payload in [
        ["os.system", None, ["echo unauthorized"], {}],
        ["reporterswatch_api.worker.process_job", None, ["../source"], {}],
        ["reporterswatch_api.worker.process_job", None, [valid], {"path": "/raw"}],
        ["reporterswatch_api.worker.process_job", {"object": True}, [valid], {}],
        ["reporterswatch_api.worker.process_job", None, [valid, valid], {}],
    ]:
        job.data = JSONSerializer.dumps(payload)
        with pytest.raises(ValueError):
            job._execute()
    assert called == []
    job.data = JSONSerializer.dumps(["reporterswatch_api.worker.process_job", None, [valid], {}])
    assert job._execute() is None
    assert called == [valid]


def test_actual_offline_fixture_pipeline_worker_roundtrip(api):
    client, app, _ = api
    job_id = accepted(api, "offline-demo.mp4", ("FACE", "TEXT", "VOICE"))
    from media_core.pipeline import OfflineMediaProcessor

    # The sole diagnostic disk escape independently checks exact canonical fixture SHA.
    processor = OfflineMediaProcessor(fixture_dir=ROOT / "demo_data", allow_synthetic_disk=True)
    process(api, job_id, processor)
    current = client.get(f"/jobs/{job_id}").json()
    assert current["status"] == "IN_REVIEW", current["processing_error"]
    review = client.get(f"/jobs/{job_id}/review").json()
    assert review["events"] and review["media_type"] == "video/mp4"
    preview = client.get(f"/jobs/{job_id}/preview")
    assert preview.status_code == 200 and preview.content[4:8] == b"ftyp"
    assert list(app.state.settings.temp_dir.iterdir()) == []


@pytest.mark.skipif(
    not os.environ.get("RW_TEST_REDIS_URL"),
    reason="RW_TEST_REDIS_URL not set; requires disposable Redis",
)
def test_actual_redis_uuid_only_and_callback_restriction(api):
    _, app, _ = api
    app.state.settings.redis_url = __import__("pydantic").SecretStr(os.environ["RW_TEST_REDIS_URL"])
    job_id = str(uuid4())
    queue = offline_queue(app.state.settings)
    execution_id = enqueue_job(app.state.settings, job_id)
    try:
        record = RestrictedJob.fetch(
            execution_id, connection=queue.connection, serializer=JSONSerializer
        )
        assert record.args == [job_id] or record.args == (job_id,)
        assert record.kwargs == {} and record.result_ttl == 0 and record.failure_ttl == 0
        assert record.serializer is JSONSerializer
        queue.connection.hset(
            record.key,
            mapping={
                "success_callback_name": "os.system",
                "failure_callback_name": "os.system",
                "stopped_callback_name": "os.system",
            },
        )
        restored = RestrictedJob.fetch(
            execution_id, connection=queue.connection, serializer=JSONSerializer
        )
        assert restored._success_callback_name is None
        assert restored._failure_callback_name == "reporterswatch_api.worker.rq_failure"
        assert restored._stopped_callback_name == "reporterswatch_api.worker.rq_stopped"
        assert restored.webhooks == []
    finally:
        queue.remove(execution_id)
        Job.fetch(execution_id, connection=queue.connection, serializer=JSONSerializer).delete()


def test_failure_callback_marks_failed_and_cleans_partial_work(api, monkeypatch):
    from types import SimpleNamespace

    from reporterswatch_api import worker
    from reporterswatch_api.lifecycle import transition

    client, app, _ = api
    job_id = accepted(api)
    with Session(app.state.engine) as db:
        job = db.get(MediaJob, job_id)
        transition(job, JobStatus.PROCESSING)
        db.commit()
    directory = worker.work_directory(app.state.settings, str(job_id))
    directory.mkdir()
    (directory / "raw-source").write_bytes(b"synthetic raw")
    draft_dir = app.state.settings.storage_dir / "drafts"
    draft_dir.mkdir()
    (draft_dir / f"{job_id}-v1.rwenc").write_bytes(b"partial-ciphertext")
    original = worker.mark_failed
    monkeypatch.setattr(
        worker,
        "mark_failed",
        lambda value: original(value, app.state.settings, safety_check=lambda _: True),
    )
    worker.rq_failure(
        SimpleNamespace(args=[str(job_id)], kwargs={}), None, RuntimeError("sensitive diagnostic")
    )
    value = client.get(f"/jobs/{job_id}").json()
    assert value["status"] == "FAILED" and value["preview_available"] is False
    assert "sensitive" not in value["processing_error"]
    assert not directory.exists() and not list(draft_dir.iterdir())
    assert client.get(f"/jobs/{job_id}/preview").status_code == 409


def test_preview_stops_at_retention_deadline_and_cleans_on_disconnect(api, monkeypatch):
    import asyncio
    import time
    from types import SimpleNamespace

    from starlette.requests import Request

    from reporterswatch_api import preview as preview_module

    client, app, _ = api
    job_id = accepted(api)

    class LargeProcessor(SyntheticProcessor):
        def process(self, request):
            result = super().process(request)
            result.output_path.write_bytes(b"masked" * (65536 // 6 + 1) * 3)
            return result

    process(api, job_id, LargeProcessor())
    clock = [time.time()]
    monkeypatch.setattr(preview_module, "time", SimpleNamespace(time=lambda: clock[0]))
    scope = {
        "type": "http",
        "method": "GET",
        "path": f"/jobs/{job_id}/preview",
        "headers": [(b"cookie", f"rw_session={client.cookies['rw_session']}".encode())],
        "asgi": {"spec_version": "2.4"},
    }
    with Session(app.state.engine) as db:
        job = db.get(MediaJob, job_id)
        response = preview_module.draft_preview(
            Request(scope), db, job, app.state.settings, safety_check=lambda _: True
        )
        received = []

        async def send(message):
            if message["type"] == "http.response.body" and message.get("body"):
                received.append(message["body"])
                clock[0] = time.time() + 90000

        async def receive():
            return {"type": "http.disconnect"}

        asyncio.run(response(scope, receive, send))
    assert sum(map(len, received)) == 65536
    assert list(app.state.settings.temp_dir.iterdir()) == []


def test_worker_cleanup_failure_blocks_even_completed_draft(api, monkeypatch):
    from reporterswatch_api import worker

    client, app, _ = api
    job_id = accepted(api)
    original = worker.clean_work
    monkeypatch.setattr(
        worker, "clean_work", lambda *args: (_ for _ in ()).throw(OSError("private tmp path"))
    )
    with pytest.raises(RuntimeError, match="Offline cleanup failed"):
        process(api, job_id)
    value = client.get(f"/jobs/{job_id}").json()
    assert value["status"] == "FAILED" and value["preview_available"] is False
    assert not list(app.state.settings.storage_dir.glob("drafts/*.rwenc"))
    monkeypatch.setattr(worker, "clean_work", original)
    worker.clean_work(app.state.settings, str(job_id), safety_check=lambda _: True)
    assert list(app.state.settings.temp_dir.iterdir()) == []
