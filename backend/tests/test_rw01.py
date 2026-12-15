"""HTTP and real FFmpeg regressions for protected masks and safe diagnostics."""

import json
import os
import shutil
import subprocess
from uuid import UUID, uuid4

import numpy as np
import pytest
from media_core.models import BoundingBox, Detection, MaskCorrection, ProcessingRequest
from media_core.pipeline import OfflineMediaProcessor
from sqlalchemy.orm import Session
from test_auth_import import api as api
from test_auth_import import sign_in, upload
from test_beta import headers, mask, ready
from test_offline import process

from reporterswatch_api.models import JobStatus, MediaJob


@pytest.fixture
def ffmpeg(monkeypatch):
    binary = os.environ.get("RW_FFMPEG", "ffmpeg")
    if not shutil.which(binary) or not shutil.which(os.environ.get("RW_FFPROBE", "ffprobe")):
        pytest.skip("Requires local FFmpeg and FFprobe")
    # Test data is synthetic and isolated. Production still requires verified tmpfs.
    monkeypatch.setattr("media_core.pipeline.is_tmpfs", lambda _: True)
    return binary


def video(ffmpeg, path, *, rate=6, frames=22, variable=False):
    subprocess.run(
        [
            ffmpeg,
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color=white:size=1280x720:rate={rate}:duration=4",
            "-vf",
            r"select=not(eq(mod(n\,3)\,1))" if variable else "null",
            "-fps_mode",
            "vfr" if variable else "cfr",
            "-frames:v",
            str(frames),
            "-an",
            "-c:v",
            "libx264",
            "-threads",
            "1",
            "-g",
            "1",
            str(path),
        ],
        capture_output=True,
        check=True,
        timeout=30,
    )
    return path


def decode(ffmpeg, path):
    return np.frombuffer(
        subprocess.check_output(
            [
                ffmpeg,
                "-nostdin",
                "-v",
                "error",
                "-i",
                str(path),
                "-pix_fmt",
                "gray",
                "-threads",
                "1",
                "-f",
                "rawvideo",
                "-",
            ],
            timeout=30,
        ),
        dtype=np.uint8,
    ).reshape(-1, 720, 1280)


class OneMissDetector:
    def detect(self, frame):
        if frame.index == 3:
            return ()
        return (
            Detection(
                kind="FACE",
                start_ms=frame.timestamp_ms,
                end_ms=frame.timestamp_ms + 1,
                confidence=0.8,
                bbox=BoundingBox(x=100, y=100, width=70, height=70),
            ),
        )


def test_direct_api_and_renderer_keep_full_masks_in_export(api, ffmpeg, tmp_path):
    client, app, _ = api
    source = video(ffmpeg, tmp_path / "synthetic-rw01.mp4")
    csrf = sign_in(api)
    imported = upload(client, csrf, source.name, source.read_bytes())
    assert imported.status_code == 201
    job_id = UUID(imported.json()["id"])
    url = f"/jobs/{job_id}"
    processor = OfflineMediaProcessor(face_detector=OneMissDetector(), fixture_dir=tmp_path)
    process(api, job_id, processor)
    first = client.get(url + "/review").json()
    protected = [event for event in first["events"] if event["is_fail_safe"]]
    assert len(protected) == 19
    assert protected[0]["id"] == "safe-frame-000003"

    before_queue = list(app.state.queued)
    malicious = mask(protected[0]["id"]) | {"start_ms": 1, "end_ms": 3}
    for edit in (malicious, malicious | {"start_ms": 500, "end_ms": 667}):
        rejected = client.post(
            url + "/corrections", headers=csrf, json={"version": 1, "masks": [edit]}
        )
        assert rejected.status_code == 422
        assert rejected.json()["code"] == "FAIL_SAFE_MASK_PROTECTED"
    assert client.get(url).json()["version"] == 1
    assert client.get(url + "/review").json()["corrections"] == []
    assert app.state.queued == before_queue
    assert client.post(url + "/export", headers=csrf, json={"version": 1}).status_code == 409

    # Calling the renderer directly must not make the correction valid.
    direct = processor.process(
        ProcessingRequest(
            job_id=uuid4(),
            source=source,
            output_dir=tmp_path,
            text_enabled=False,
            voice_enabled=False,
            audio_pii_enabled=False,
            mask_corrections=(MaskCorrection.model_validate(malicious),),
        )
    )
    assert direct.status == "SAFE_BLOCKED"
    assert direct.error_code == "FAIL_SAFE_MASK_PROTECTED"
    assert direct.output_path is None

    # A normal replacement and an additive mask spanning the fallback are both legal.
    normal = mask(first["events"][0]["id"]) | {"start_ms": 0, "end_ms": 166}
    addition = mask(None) | {
        "id": "manual-2",
        "start_ms": 500,
        "end_ms": 667,
    }
    changed = client.post(
        url + "/corrections", headers=csrf, json={"version": 1, "masks": [normal, addition]}
    )
    assert changed.status_code == 200 and changed.json()["version"] == 2
    assert client.get(url + "/preview").status_code == 409
    process(api, job_id, processor)
    assert client.get(url).json()["status"] == "IN_REVIEW"
    for version in (1, 2):
        assert (
            client.post(url + "/export", headers=csrf, json={"version": version}).status_code == 409
        )
    approved = client.post(
        url + "/approve", headers=csrf, json={"version": 2, "acknowledged": True}
    )
    assert approved.status_code == 200
    result = client.post(url + "/export", headers=csrf, json={"version": 2})
    assert result.status_code == 200
    exported = tmp_path / "exported-v2.mp4"
    exported.write_bytes(result.content)
    frames = decode(ffmpeg, exported)
    assert len(frames) == 22
    assert int(frames[3:].max()) <= 2
    assert int(frames[0, 25:80, 15:55].max()) <= 2
    assert int(frames[0, 105:165, 105:165].min()) >= 240


@pytest.mark.parametrize(
    "old_status", [JobStatus.IN_REVIEW, JobStatus.APPROVED, JobStatus.EXPORTED]
)
def test_legacy_replaced_system_mask_is_quarantined_but_can_be_regenerated(api, old_status):
    client, app, _ = api
    job_id = ready(api)
    url = f"/jobs/{job_id}"
    csrf = headers(api)
    with Session(app.state.engine) as db:
        job = db.get(MediaJob, job_id)
        job.status = old_status
        if old_status != JobStatus.IN_REVIEW:
            job.approved_version = 1
        job.mask_corrections = [mask("safe-frame-000003")]
        db.commit()
    current = client.get(url).json()
    assert current["processing_error_code"] == "FAIL_SAFE_MASK_PROTECTED"
    assert not current["preview_available"] and not current["export_available"]
    for response in (
        client.get(url + "/preview"),
        client.post(url + "/export", headers=csrf, json={"version": 1}),
        client.post(url + "/approve", headers=csrf, json={"version": 1, "acknowledged": True}),
    ):
        assert response.status_code == 409
        assert response.json()["code"] == "FAIL_SAFE_MASK_PROTECTED"
    repair = client.post(url + "/corrections", headers=csrf, json={"version": 1, "masks": []})
    assert repair.status_code == 200
    assert repair.json()["version"] == 2 and repair.json()["approved_version"] is None
    process(api, job_id)
    assert client.get(url).json()["preview_available"]
    assert client.post(url + "/export", headers=csrf, json={"version": 2}).status_code == 409


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [
        ("text", "OCR_ADAPTER_UNAVAILABLE"),
        ("voice", "ASR_ADAPTER_UNAVAILABLE"),
        ("budget", "RESOURCE_BUDGET_EXCEEDED"),
        ("late-decode", "MEDIA_DECODE_FAILED"),
    ],
)
def test_actual_worker_diagnostics_through_http(
    api, ffmpeg, tmp_path, scenario, expected, caplog, monkeypatch
):
    client, _, _ = api
    features = ("TEXT",) if scenario == "text" else ("FACE",)
    source = tmp_path / "synthetic-input.mp4"
    if scenario == "voice":
        source = source.with_suffix(".mp3")
        subprocess.run(
            [
                ffmpeg,
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=1",
                "-c:a",
                "libmp3lame",
                str(source),
            ],
            capture_output=True,
            check=True,
            timeout=30,
        )
        features = ("VOICE",)
    else:
        video(
            ffmpeg,
            source,
            rate=30 if scenario == "budget" else 6,
            frames=60 if scenario == "budget" else 22,
        )
    if scenario == "late-decode":
        corrupt_packet(source, -1)
    if scenario == "budget":
        # A constrained working set, rather than total decoded source size.
        monkeypatch.setattr("media_core.pipeline.MAX_RAW_BYTES", 1024)
    csrf = sign_in(api)
    imported = upload(client, csrf, source.name, source.read_bytes(), features)
    assert imported.status_code == 201, imported.text
    job_id = UUID(imported.json()["id"])
    process(api, job_id, OfflineMediaProcessor(fixture_dir=tmp_path))
    url = f"/jobs/{job_id}"
    job = client.get(url).json()
    assert job["status"] == "SAFE_BLOCKED" and job["processing_error_code"] == expected
    assert job["processing_error"] and expected not in job["processing_error"]
    assert str(tmp_path) not in job["processing_error"] + caplog.text
    assert not job["preview_available"] and not job["export_available"]
    assert client.get(url + "/preview").status_code == 409
    assert client.post(url + "/export", headers=csrf, json={"version": 1}).status_code == 409


def test_valid_vfr_worker_reaches_review_without_removing_export_gate(api, ffmpeg, tmp_path):
    client, _, _ = api
    source = video(ffmpeg, tmp_path / "synthetic-vfr.mp4", rate=12, variable=True)
    csrf = sign_in(api)
    imported = upload(client, csrf, source.name, source.read_bytes())
    assert imported.status_code == 201
    job_id = UUID(imported.json()["id"])
    process(api, job_id, OfflineMediaProcessor(fixture_dir=tmp_path))
    url = f"/jobs/{job_id}"
    job = client.get(url).json()
    assert job["status"] == "IN_REVIEW" and job["processing_error_code"] is None
    assert client.get(url + "/preview").status_code == 200
    assert client.post(url + "/export", headers=csrf, json={"version": 1}).status_code == 409


def corrupt_packet(file, packet):
    info = subprocess.check_output(
        [
            os.environ.get("RW_FFPROBE", "ffprobe"),
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_packets",
            "-show_entries",
            "packet=pos,size",
            "-of",
            "json",
            str(file),
        ],
        timeout=30,
    )
    with file.open("r+b") as output:
        entry = json.loads(info)["packets"][packet]
        output.seek(int(entry["pos"]))
        output.write(bytes(int(entry["size"])))


def test_actual_smoke_decode_error_has_public_code(api, ffmpeg, tmp_path):
    client, _, _ = api
    source = video(ffmpeg, tmp_path / "synthetic-corrupted.mp4")
    corrupt_packet(source, 0)
    rejected = upload(client, sign_in(api), source.name, source.read_bytes())
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "MEDIA_DECODE_FAILED"
    assert str(tmp_path) not in rejected.text
