from fractions import Fraction
from io import BytesIO
from uuid import UUID

import av
import numpy as np
import pytest
from media_core.pipeline import OfflineMediaProcessor
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_auth_import import api as api
from test_auth_import import sign_in, upload
from test_beta import fresh_code
from test_offline import process
from test_rw01 import OneMissDetector, decode, video
from test_rw01 import ffmpeg as ffmpeg

from reporterswatch_api.config import Settings
from reporterswatch_api.models import AuditEvent


def test_protected_clip_preserves_close_vfr_frames(api, ffmpeg, tmp_path):
    client, _, _ = api
    raw = tmp_path / "vfr-close.mp4"
    ticks = (0, 1000, 2000, 3000, 3500, 3575, 5000, 6000, 7000, 8000, 9000, 10000)
    with av.open(str(raw), "w") as movie:
        stream = movie.add_stream("libx264", rate=30, options={"preset": "ultrafast"})
        stream.width, stream.height, stream.pix_fmt = 1280, 720, "yuv420p"
        stream.codec_context.thread_count = 1
        stream.codec_context.time_base = stream.time_base = Fraction(1, 30000)
        for index, stamp in enumerate(ticks):
            pixels = np.full((720, 1280), 220 if 3 <= index < 8 else 32, np.uint8)
            frame = av.VideoFrame.from_ndarray(pixels, format="gray")
            frame.pts, frame.time_base = stamp, Fraction(1, 30000)
            for packet in stream.encode(frame):
                movie.mux(packet)
        for packet in stream.encode():
            movie.mux(packet)
    auth = sign_in(api)
    created = upload(client, auth, raw.name, raw.read_bytes())
    assert created.status_code == 201
    job_id = UUID(created.json()["id"])
    process(api, job_id, OfflineMediaProcessor(face_detector=OneMissDetector()))
    response = client.post(
        f"/jobs/{job_id}/uncertainty/preview",
        headers=auth,
        json={
            "version": 1,
            "start_ms": 100,
            "end_ms": 230,
            "reason": "Sprawdzenie podglądu klatek VFR",
            "totp": fresh_code(api, "editor"),
        },
    )
    assert response.status_code == 200
    assert response.headers["x-review-receipt"]
    with av.open(BytesIO(response.content)) as clip:
        assert not clip.streams.audio
        samples = [
            (frame.pts * frame.time_base, frame.to_ndarray(format="gray"))
            for frame in clip.decode(video=0)
        ]
    assert len(samples) == 5
    times = [stamp for stamp, _ in samples]
    assert times == [Fraction(tick - 3000, 30000) for tick in ticks[3:8]]
    assert all(int(np.median(pixels)) > 200 for _, pixels in samples)


@pytest.mark.parametrize("decision", ["remove", "replace"])
def test_fresh_mfa_interval_receipt_audit_and_real_pixels(api, ffmpeg, tmp_path, decision):
    client, app, _ = api
    raw = video(ffmpeg, tmp_path / "synthetic.mp4")
    auth = sign_in(api)
    created = upload(client, auth, raw.name, raw.read_bytes())
    job_id = UUID(created.json()["id"])
    url = f"/jobs/{job_id}"
    processor = OfflineMediaProcessor(face_detector=OneMissDetector(), fixture_dir=tmp_path)
    process(api, job_id, processor)
    assert (
        client.post(
            url + "/approve", json={"version": 1, "acknowledged": True}, headers=auth
        ).status_code
        == 200
    )
    body = {
        "version": 1,
        "start_ms": 500,
        "end_ms": 1000,
        "reason": "Zweryfikowano materiał testowy",
    }
    preview_url = url + "/uncertainty/preview"
    resolve_url = url + "/uncertainty/resolve"
    assert client.post(preview_url, json=body, headers=auth).status_code == 422
    invalid = body | {"totp": "000000"}
    assert client.post(preview_url, json=invalid, headers=auth).status_code == 401
    payload = body | {"totp": fresh_code(api, "editor")}
    assert client.post(preview_url, json=payload | {"start_ms": 0}, headers=auth).status_code == 409
    preview = client.post(preview_url, json=payload, headers=auth)
    assert preview.status_code == 200
    assert preview.headers["cache-control"] == "private, no-store"
    excerpt = tmp_path / "excerpt.mp4"
    excerpt.write_bytes(preview.content)
    clipped = decode(ffmpeg, excerpt)
    assert len(clipped) == 3 and int(clipped.min()) > 240
    resolve = body | {
        "receipt": preview.headers["x-review-receipt"],
        "acknowledged": True,
        "decision": decision,
        "boxes": [{"x": 20, "y": 20, "width": 60, "height": 60}] if decision == "replace" else [],
    }
    assert (
        client.post(resolve_url, json=resolve | {"acknowledged": False}, headers=auth).status_code
        == 422
    )
    assert (
        client.post(resolve_url, json=resolve | {"start_ms": 667}, headers=auth).status_code == 403
    )
    assert (
        client.post(resolve_url, json=resolve | {"receipt": "0.invalid"}, headers=auth).status_code
        == 403
    )
    updated = client.post(resolve_url, json=resolve, headers=auth)
    assert updated.status_code == 200
    assert updated.json()["version"] == 2 and updated.json()["approved_version"] is None
    process(api, job_id, processor)
    assert client.get(url).json()["status"] == "IN_REVIEW"
    assert client.post(resolve_url, json=resolve, headers=auth).status_code == 409
    out = tmp_path / "draft.mp4"
    out.write_bytes(client.get(url + "/preview").content)
    frames = decode(ffmpeg, out)
    assert int(frames[3:6, 250:350, 250:350].min()) > 240
    assert int(frames[6:].max()) <= 2
    if decision == "replace":
        assert int(frames[3:6, 24:75, 24:75].max()) <= 2
    else:
        assert int(frames[3:6, 24:75, 24:75].min()) > 240
    assert client.post(url + "/export", json={"version": 2}, headers=auth).status_code == 409
    assert client.post(url + "/export", json={"version": 1}, headers=auth).status_code == 409
    assert (
        client.post(
            url + "/approve", json={"version": 2, "acknowledged": True}, headers=auth
        ).status_code
        == 200
    )
    assert client.post(url + "/export", json={"version": 2}, headers=auth).status_code == 200
    with Session(app.state.engine) as db:
        record = db.scalar(select(AuditEvent).where(AuditEvent.action == "UNCERTAINTY_RESOLVE"))
        assert record.details["decision"] == decision
        assert record.details["version"] == 2 and len(record.details["reason_digest"]) == 64
        assert body["reason"] not in str(record.details)


def test_disabled_and_misconfigured_test_mode(api):
    client, _, _ = api
    assert client.get("/auth/test-mode").json() == {"enabled": False}
    assert client.post("/auth/login", json={"login": "test", "password": "test"}).status_code == 401
    with pytest.raises(ValidationError):
        Settings(env="dev", enable_test_account=True)
    with pytest.raises(ValidationError):
        Settings(env="test", enable_test_account=True)
    with pytest.raises(ValidationError):
        Settings(env="dev", uat_synthetic_clips=True)


def test_technical_failure_has_no_manual_preview(api, ffmpeg, tmp_path):
    client, _, _ = api
    raw = video(ffmpeg, tmp_path / "synthetic.mp4")
    auth = sign_in(api)
    job_id = UUID(upload(client, auth, raw.name, raw.read_bytes(), features=("TEXT",)).json()["id"])
    process(api, job_id, OfflineMediaProcessor(fixture_dir=tmp_path))
    assert client.get(f"/jobs/{job_id}").json()["status"] == "SAFE_BLOCKED"
    body = {
        "version": 1,
        "start_ms": 0,
        "end_ms": 1000,
        "reason": "Próba techniczna scenariusza",
        "totp": fresh_code(api, "editor"),
    }
    assert (
        client.post(f"/jobs/{job_id}/uncertainty/preview", json=body, headers=auth).status_code
        == 409
    )
    assert (
        client.post(f"/jobs/{job_id}/export", json={"version": 1}, headers=auth).status_code == 409
    )
