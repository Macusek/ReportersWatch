"""Beta workflow security and retention regressions, synthetic data only."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pyotp
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_auth_import import ROOT, sign_in, upload
from test_auth_import import api as api
from test_offline import SyntheticProcessor, accepted, process

from reporterswatch_api.models import AuditEvent, MediaJob, User
from reporterswatch_api.retention import sweep_expired
from reporterswatch_api.security import decrypt_totp, key_bytes


def headers(api):
    return {"X-CSRF-Token": api[0].get("/auth/me").json()["csrf_token"]}


def fresh_code(api, name):
    _, app, _ = api
    with Session(app.state.engine) as db:
        user = db.scalar(select(User).where(User.login == name))
        secret = decrypt_totp(user.totp_ciphertext, key_bytes(app.state.settings))
        return pyotp.TOTP(secret).at((int(time.time()) // 30 + 1) * 30)


def ready(api):
    job_id = accepted(api)
    process(api, job_id)
    return job_id


def mask(event="mask-1"):
    return {
        "id": "manual-1",
        "event_id": event,
        "kind": "FACE",
        "start_ms": 0,
        "end_ms": 900,
        "bbox": {"x": 10, "y": 20, "width": 50, "height": 70},
    }


def test_approve_export_correction_new_version_reapprove(api):
    client, app, _ = api
    job_id = ready(api)
    hdr = headers(api)
    url = f"/jobs/{job_id}"
    assert client.post(url + "/export", headers=hdr, json={"version": 1}).status_code == 409
    assert (
        client.post(
            url + "/approve", headers=hdr, json={"version": 1, "acknowledged": False}
        ).status_code
        == 422
    )
    assert (
        client.post(
            url + "/approve", headers=hdr, json={"version": 0, "acknowledged": True}
        ).status_code
        == 422
    )
    assert (
        client.post(
            url + "/approve", headers=hdr, json={"version": 2, "acknowledged": True}
        ).status_code
        == 409
    )
    approved = client.post(url + "/approve", headers=hdr, json={"version": 1, "acknowledged": True})
    assert approved.status_code == 200, approved.text
    assert approved.json()["approved_version"] == 1 and approved.json()["export_available"]
    binary = client.post(url + "/export", headers=hdr, json={"version": 1})
    assert binary.status_code == 200 and binary.content == b"synthetic-draft-only-bytes"
    assert binary.headers["content-disposition"].startswith("attachment;")
    assert client.get(url).json()["status"] == "EXPORTED"
    assert client.get(url + "/preview").status_code == 200
    assert client.post(url + "/export", headers=hdr, json={"version": 1}).content == binary.content
    corrected = client.post(
        url + "/corrections", headers=hdr, json={"version": 1, "masks": [mask()]}
    )
    assert corrected.status_code == 200, corrected.text
    value = corrected.json()
    assert value["version"] == 2 and value["status"] == "QUEUED"
    assert (
        value["approved_version"] is None
        and not value["export_available"]
        and not value["preview_available"]
    )
    assert client.get(url + "/preview").status_code == 409
    assert (
        client.post(
            url + "/approve", headers=hdr, json={"version": 1, "acknowledged": True}
        ).status_code
        == 409
    )
    assert client.post(url + "/export", headers=hdr, json={"version": 1}).status_code == 409
    assert client.post(url + "/export", headers=hdr, json={"version": 2}).status_code == 409
    captured = []

    class Capture(SyntheticProcessor):
        def process(self, request):
            captured.append(request)
            assert request.source.read_bytes() == (ROOT / "demo_data/synthetic.mp4").read_bytes()
            return super().process(request)

    process(api, job_id, Capture())
    assert captured[0].version == 2 and captured[0].mask_corrections[0].id == "manual-1"
    review = client.get(url + "/review").json()
    assert review["corrections"] == [mask()]
    assert review["statistics"]["face_count"] == 1
    assert review["statistics"]["processing_ms"] >= 0
    assert client.post(url + "/export", headers=hdr, json={"version": 2}).status_code == 409
    assert (
        client.post(
            url + "/approve", headers=hdr, json={"version": 2, "acknowledged": True}
        ).status_code
        == 200
    )
    assert client.post(url + "/export", headers=hdr, json={"version": 2}).status_code == 200
    with Session(app.state.engine) as db:
        actions = [event.action for event in db.scalars(select(AuditEvent))]
        assert "CORRECTION" in actions and "APPROVAL" in actions and "EXPORT" in actions
    assert list(app.state.settings.temp_dir.iterdir()) == []


@pytest.mark.parametrize(
    "bad",
    [
        {"event_id": "missing"},
        {"end_ms": 999999},
        {"bbox": {"x": 1270, "y": 0, "width": 50, "height": 20}},
        {"bbox": {"x": 0, "y": -1, "width": 50, "height": 20}},
        {"kind": "VOICE"},
    ],
)
def test_invalid_correction_never_revokes_valid_version(api, bad):
    client, _, _ = api
    job_id = ready(api)
    payload = mask()
    payload.update(bad)
    response = client.post(
        f"/jobs/{job_id}/corrections", headers=headers(api), json={"version": 1, "masks": [payload]}
    )
    assert response.status_code == 422
    assert client.get(f"/jobs/{job_id}").json()["version"] == 1
    assert client.get(f"/jobs/{job_id}/preview").status_code == 200


@pytest.mark.parametrize("actor", ["editor", "admin", "recovery"])
def test_all_three_roles_recover_exact_original_with_new_mfa_and_reason_digest(api, actor):
    client, app, _ = api
    job_id = ready(api)
    if actor != "editor":
        sign_in(api, actor)
    hdr = headers(api)
    url = f"/jobs/{job_id}/recover"
    assert (
        client.post(
            url,
            headers=hdr,
            json={"totp": api[2][actor]["totp"], "reason": "Synthetic review purpose"},
        ).status_code
        == 401
    )
    code = fresh_code(api, actor)
    reason = "  Synthetic review purpose  "
    response = client.post(url, headers=hdr, json={"totp": code, "reason": reason})
    assert response.status_code == 200, response.text
    assert response.content == (ROOT / "demo_data/synthetic.mp4").read_bytes()
    assert response.headers["content-disposition"].startswith('attachment; filename="original-')
    assert client.post(url, headers=hdr, json={"totp": code, "reason": reason}).status_code == 401
    with Session(app.state.engine) as db:
        successes = db.scalars(
            select(AuditEvent).where(AuditEvent.action == "RECOVER", AuditEvent.result == "SUCCESS")
        ).all()
        assert len(successes) == 1
        details = successes[0].details
        assert len(details["reason_digest"]) == 64 and details["reason_length"] == len(
            reason.strip()
        )
        assert reason.strip() not in json.dumps(details)
    assert list(app.state.settings.temp_dir.iterdir()) == []
    if actor == "recovery":
        assert client.get("/jobs").json()["total"] == 1
        assert client.get(f"/jobs/{job_id}").status_code == 200
        assert client.get(f"/jobs/{job_id}/preview").status_code == 403
        assert client.get(f"/jobs/{job_id}/review").status_code == 403
        for suffix, payload in [
            ("export", {"version": 1}),
            ("approve", {"version": 1, "acknowledged": True}),
            ("corrections", {"version": 1, "masks": []}),
        ]:
            assert (
                client.post(f"/jobs/{job_id}/{suffix}", headers=hdr, json=payload).status_code
                == 403
            )


@pytest.mark.parametrize("name", ["synthetic.mov", "synthetic.mp3"])
def test_recovery_keeps_original_container_bytes(api, name):
    client, _, _ = api
    job_id = accepted(api, name)
    response = client.post(
        f"/jobs/{job_id}/recover",
        headers=headers(api),
        json={"totp": fresh_code(api, "editor"), "reason": "Synthetic container integrity"},
    )
    assert response.status_code == 200, response.text
    assert response.content == (ROOT / "demo_data" / name).read_bytes()
    assert name.rsplit(".", 1)[1] in response.headers["content-disposition"]


def test_recovery_reason_owner_expiry_csrf_tamper_and_rate_limit(api):
    client, app, _ = api
    job_id = ready(api)
    url = f"/jobs/{job_id}/recover"
    code = fresh_code(api, "editor")
    assert (
        client.post(url, headers=headers(api), json={"totp": code, "reason": "short"}).status_code
        == 422
    )
    assert (
        client.post(url, json={"totp": code, "reason": "Synthetic diagnostic reason"}).status_code
        == 403
    )
    sign_in(api, "other")
    assert (
        client.post(
            url,
            headers=headers(api),
            json={"totp": fresh_code(api, "other"), "reason": "Synthetic diagnostic reason"},
        ).status_code
        == 404
    )
    sign_in(api, "admin")
    hdr = headers(api)
    for _ in range(5):
        assert (
            client.post(
                url, headers=hdr, json={"totp": "xxxxxx", "reason": "Synthetic diagnostic reason"}
            ).status_code
            == 401
        )
    assert (
        client.post(
            url,
            headers=hdr,
            json={"totp": fresh_code(api, "admin"), "reason": "Synthetic diagnostic reason"},
        ).status_code
        == 429
    )
    with Session(app.state.engine) as db:
        job = db.get(MediaJob, job_id)
        job.created_at = datetime.now(UTC) - timedelta(days=1)
        job.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert (
        client.post(
            url, headers=hdr, json={"totp": "xxxxxx", "reason": "Synthetic diagnostic reason"}
        ).status_code
        == 410
    )


def test_json_mutations_are_bounded_and_do_not_echo_sensitive_input(api):
    client, _, _ = api
    job_id = ready(api)
    sensitive = "never-echo-synthetic-MFA-reason-"
    for suffix in ("recover", "corrections"):
        response = client.post(
            f"/jobs/{job_id}/{suffix}",
            headers={**headers(api), "Content-Type": "application/json"},
            content=(sensitive * 10000).encode(),
        )
        assert response.status_code == 413 and sensitive not in response.text


def test_retention_policy_future_jobs_and_sweep_isolated_retry(api, monkeypatch):
    client, app, _ = api
    first = ready(api)
    original_expiry = client.get(f"/jobs/{first}").json()["expires_at"]
    assert client.get("/settings/retention").json() == {"seconds": 86400}
    assert (
        client.put("/settings/retention", headers=headers(api), json={"seconds": 5}).status_code
        == 403
    )
    sign_in(api, "admin")
    hdr = headers(api)
    for invalid in (4, 604801):
        assert (
            client.put("/settings/retention", headers=hdr, json={"seconds": invalid}).status_code
            == 422
        )
    assert client.put("/settings/retention", headers=hdr, json={"seconds": 5}).json() == {
        "seconds": 5
    }
    assert client.get(f"/jobs/{first}").json()["expires_at"] == original_expiry
    second_response = upload(
        client, hdr, "synthetic.mp4", (ROOT / "demo_data/synthetic.mp4").read_bytes()
    )
    second = UUID(second_response.json()["id"])
    value = second_response.json()
    assert (
        datetime.fromisoformat(value["expires_at"]) - datetime.fromisoformat(value["created_at"])
    ).total_seconds() == 5
    assert (
        client.put("/settings/retention", headers=hdr, json={"seconds": 604800}).status_code == 200
    )
    with Session(app.state.engine) as db:
        job = db.get(MediaJob, first)
        job.created_at = datetime.now(UTC) - timedelta(days=1)
        job.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    target = app.state.settings.temp_dir / f"work-{first}"
    target.mkdir()
    (target / "synthetic-buffer").write_bytes(b"synthetic")
    untouched = app.state.settings.temp_dir / "unrelated-buffer"
    untouched.mkdir()
    (untouched / "safe").write_bytes(b"other")
    from pathlib import Path

    original_unlink = Path.unlink
    original_path = app.state.settings.storage_dir / "originals" / f"{first}.rwenc"

    def fail_one(path, *args, **kwargs):
        if path == original_path:
            raise PermissionError("synthetic denial")
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_one)
    sweep_expired(app.state.settings, safety_check=lambda _: True)
    assert client.get(f"/jobs/{first}").json()["status"] == "EXPIRED"
    assert client.get(f"/jobs/{first}").json()["processing_error"]
    assert original_path.exists()
    assert not target.exists() and untouched.exists()
    with Session(app.state.engine) as db:
        before = len(
            db.scalars(select(AuditEvent).where(AuditEvent.action == "RETENTION_DELETE")).all()
        )
    sweep_expired(app.state.settings, safety_check=lambda _: True)
    with Session(app.state.engine) as db:
        assert (
            len(db.scalars(select(AuditEvent).where(AuditEvent.action == "RETENTION_DELETE")).all())
            == before
        )
    monkeypatch.setattr(Path, "unlink", original_unlink)
    sweep_expired(app.state.settings, safety_check=lambda _: True)
    assert not original_path.exists()
    assert client.get(f"/jobs/{second}").json()["status"] == "QUEUED"
    assert (app.state.settings.storage_dir / "originals" / f"{second}.rwenc").exists()


def test_concurrent_corrections_cas_exactly_one_winner(api):
    client, _, _ = api
    job_id = ready(api)
    hdr = headers(api)
    payload = {"version": 1, "masks": [mask()]}

    def submit():
        return client.post(f"/jobs/{job_id}/corrections", headers=hdr, json=payload).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: submit(), range(2)))
    assert sorted(outcomes) == [200, 409]
    assert client.get(f"/jobs/{job_id}").json()["version"] == 2


def test_concurrent_export_and_correction_never_export_new_unapproved_version(api):
    client, app, _ = api
    job_id = ready(api)
    hdr = headers(api)
    assert (
        client.post(
            f"/jobs/{job_id}/approve", headers=hdr, json={"version": 1, "acknowledged": True}
        ).status_code
        == 200
    )

    def export():
        response = client.post(f"/jobs/{job_id}/export", headers=hdr, json={"version": 1})
        assert response.status_code in (200, 409)
        if response.status_code == 200:
            assert response.content == b"synthetic-draft-only-bytes"
        return response.status_code

    def correction():
        return client.post(
            f"/jobs/{job_id}/corrections", headers=hdr, json={"version": 1, "masks": []}
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        left = pool.submit(export)
        right = pool.submit(correction)
        assert right.result() == 200
        left.result()
    current = client.get(f"/jobs/{job_id}").json()
    assert current["version"] == 2 and current["approved_version"] is None
    assert (
        client.post(f"/jobs/{job_id}/export", headers=hdr, json={"version": 2}).status_code == 409
    )
    assert list(app.state.settings.temp_dir.iterdir()) == []


def test_recovery_rejects_tampered_original_without_plaintext(api):
    client, app, _ = api
    job_id = ready(api)
    with Session(app.state.engine) as db:
        job = db.get(MediaJob, job_id)
        path = app.state.settings.storage_dir / job.encrypted_object_key
        cipher = bytearray(path.read_bytes())
        cipher[-1] ^= 1
        path.write_bytes(cipher)
    response = client.post(
        f"/jobs/{job_id}/recover",
        headers=headers(api),
        json={"totp": fresh_code(api, "editor"), "reason": "Synthetic integrity verification"},
    )
    assert response.status_code == 409
    assert b"ftyp" not in response.content
    assert list(app.state.settings.temp_dir.iterdir()) == []
    with Session(app.state.engine) as db:
        event = db.scalar(
            select(AuditEvent).where(
                AuditEvent.action == "RECOVER", AuditEvent.result == "INTEGRITY_DENIED"
            )
        )
        assert event is not None and event.actor_id is not None


def test_worker_cannot_restore_review_after_retention_sweep(api):
    client, app, _ = api
    job_id = accepted(api)

    class ExpireDuringProcessing(SyntheticProcessor):
        def process(self, request):
            result = super().process(request)
            with Session(app.state.engine) as db:
                current = db.get(MediaJob, job_id)
                current.created_at = datetime.now(UTC) - timedelta(days=1)
                current.expires_at = datetime.now(UTC) - timedelta(seconds=1)
                db.commit()
            sweep_expired(app.state.settings, safety_check=lambda _: True)
            return result

    process(api, job_id, ExpireDuringProcessing())
    value = client.get(f"/jobs/{job_id}").json()
    assert value["status"] == "EXPIRED" and value["preview_available"] is False
    assert value["approved_version"] is None
    assert not list(app.state.settings.storage_dir.rglob("*.rwenc"))
    assert list(app.state.settings.temp_dir.iterdir()) == []


def test_concurrent_first_retention_read_has_one_policy(api):
    client, app, _ = api
    sign_in(api)
    with ThreadPoolExecutor(max_workers=2) as pool:
        values = list(pool.map(lambda _: client.get("/settings/retention"), range(2)))
    assert all(
        response.status_code == 200 and response.json() == {"seconds": 86400} for response in values
    )
    from reporterswatch_api.models import RetentionPolicy

    with Session(app.state.engine) as db:
        assert len(db.scalars(select(RetentionPolicy)).all()) == 1
