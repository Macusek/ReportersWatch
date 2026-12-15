import time
from uuid import UUID

from media_core.pipeline import OfflineMediaProcessor
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_auth_import import api as api
from test_auth_import import sign_in, upload
from test_beta import fresh_code
from test_offline import process
from test_rw01 import OneMissDetector, video
from test_rw01 import ffmpeg as ffmpeg

from reporterswatch_api.manual_verification import Scope, signature
from reporterswatch_api.models import AuditEvent, MediaJob


def test_batch_validates_all_grants_before_committing_or_enqueueing(api, ffmpeg, tmp_path):
    client, app, _ = api
    original = video(ffmpeg, tmp_path / "synthetic.mp4")
    auth = sign_in(api)
    job_id = UUID(upload(client, auth, original.name, original.read_bytes()).json()["id"])
    url = f"/jobs/{job_id}"
    processor = OfflineMediaProcessor(face_detector=OneMissDetector(), fixture_dir=tmp_path)
    process(api, job_id, processor)
    assert (
        client.post(
            url + "/approve",
            headers=auth,
            json={
                "version": 1,
                "acknowledged": True,
            },
        ).status_code
        == 200
    )
    authorization = {
        "version": 1,
        "start_ms": 500,
        "end_ms": 1500,
        "reason": "Weryfikacja dwóch odcinków syntetycznych",
    }
    preview = url + "/uncertainty/preview"
    assert client.post(preview, json=authorization, headers=auth).status_code == 422
    authorized = client.post(
        preview,
        headers=auth,
        json=authorization
        | {
            "totp": fresh_code(api, "editor"),
        },
    )
    assert authorized.status_code == 200
    bounds = {"x": 20, "y": 20, "width": 60, "height": 60}
    grant = {
        "grant_start_ms": 500,
        "grant_end_ms": 1500,
        "receipt": authorized.headers["x-review-receipt"],
    }
    first = grant | {"start_ms": 500, "end_ms": 1000, "decision": "replace", "boxes": [bounds]}
    second = grant | {"start_ms": 1000, "end_ms": 1500, "decision": "remove"}
    payload = {
        "version": 1,
        "protected_acknowledged": True,
        "protected_reason": "Zweryfikowana cała partia",
        "masks": [
            {"id": "ordinary", "kind": "FACE", "bbox": bounds, "start_ms": 0, "end_ms": 1500}
        ],
        "protected_changes": [first, second],
    }
    queue = list(app.state.queued)
    endpoint = url + "/corrections"
    assert client.post(endpoint, json=payload).status_code == 403
    assert (
        client.post(
            endpoint, json=payload | {"protected_acknowledged": 1}, headers=auth
        ).status_code
        == 422
    )
    with Session(app.state.engine) as db:
        deadline = int(time.time()) - 1
        job = db.get(MediaJob, job_id)
        digest = signature(
            app.state.settings, job, Scope(1, 500, 1500), client.cookies["rw_session"], deadline
        )
    for invalidate, status in (
        ({"receipt": f"{deadline}.{digest}"}, 403),
        ({"receipt": "0.invalid"}, 403),
        ({"end_ms": 1600}, 403),
        ({"start_ms": 900}, 409),
        ({"decision": "replace", "boxes": [bounds | {"x": 1270}]}, 422),
    ):
        response = client.post(
            endpoint,
            json=payload | {"protected_changes": [first, second | invalidate]},
            headers=auth,
        )
        assert response.status_code == status, response.text
        assert client.get(url).json()["approved_version"] == 1
        assert list(app.state.queued) == queue
        with Session(app.state.engine) as db:
            job = db.get(MediaJob, job_id)
            assert job.version == 1 and not job.mask_corrections and not job.manual_verifications
            assert not list(
                db.scalars(select(AuditEvent).where(AuditEvent.action == "UNCERTAINTY_RESOLVE"))
            )

    saved = client.post(endpoint, json=payload, headers=auth)
    assert saved.status_code == 200 and saved.json()["version"] == 2
    assert saved.json()["approved_version"] is None
    assert list(app.state.queued) == [*queue, str(job_id)]
    with Session(app.state.engine) as db:
        job = db.get(MediaJob, job_id)
        assert len(job.mask_corrections) == 1 and len(job.manual_verifications) == 2
        records = list(
            db.scalars(select(AuditEvent).where(AuditEvent.action == "UNCERTAINTY_RESOLVE"))
        )
        assert {(item.details["start_ms"], item.details["decision"]) for item in records} == {
            (500, "replace"),
            (1000, "remove"),
        }
        assert all(item.details["authentication"] == "MFA" for item in records)
    process(api, job_id, processor)
    assert client.get(url).json()["status"] == "IN_REVIEW"
    assert client.post(url + "/export", headers=auth, json={"version": 2}).status_code == 409
