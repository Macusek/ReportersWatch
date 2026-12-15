from uuid import UUID

import av
from media_core.pipeline import OfflineMediaProcessor
from test_auth_import import api as api
from test_auth_import import sign_in, upload
from test_offline import process
from test_rw01 import OneMissDetector, video
from test_rw01 import ffmpeg as ffmpeg


def test_keyframes_on_vfr_and_protected_track_cannot_be_removed(api, ffmpeg, tmp_path):
    client, _, _ = api
    raw = video(ffmpeg, tmp_path / "vfr.mp4", variable=True)
    auth = sign_in(api)
    job = upload(client, auth, raw.name, raw.read_bytes())
    job_id = UUID(job.json()["id"])
    url = f"/jobs/{job_id}"
    processor = OfflineMediaProcessor(face_detector=OneMissDetector(), fixture_dir=tmp_path)
    process(api, job_id, processor)
    events = client.get(url + "/review").json()["events"]
    face = next(event for event in events if not event["is_fail_safe"])
    full = next(event for event in events if event["is_fail_safe"])
    box = {"x": 400, "y": 120, "width": 60, "height": 80}
    shifted = box | {"x": 640, "width": 90}
    mask = {
        "id": "test-keyframes",
        "track_id": face["track_id"],
        "kind": "FACE",
        "start_ms": 0,
        "end_ms": full["start_ms"],
        "bbox": box,
        "keyframes": [{"at_ms": 0, "bbox": box}, {"at_ms": 500, "bbox": shifted}],
    }
    payload = {"version": 1, "masks": [mask]}
    protected = mask | {"track_id": full["id"], "operation": "remove", "keyframes": []}
    response = client.post(
        url + "/corrections", headers=auth, json=payload | {"masks": [protected]}
    )
    assert response.status_code == 422 and response.json()["code"] == "FAIL_SAFE_MASK_PROTECTED"
    offscreen = mask | {"keyframes": [{"at_ms": 0, "bbox": box | {"x": 1270}}]}
    assert (
        client.post(
            url + "/corrections", headers=auth, json=payload | {"masks": [offscreen]}
        ).status_code
        == 422
    )
    updated = client.post(url + "/corrections", headers=auth, json=payload)
    assert updated.status_code == 200 and updated.json()["version"] == 2
    process(api, job_id, processor)
    assert client.get(url).json()["status"] == "IN_REVIEW"
    draft = tmp_path / "draft.mp4"
    draft.write_bytes(client.get(url + "/preview").content)
    observed_times = []
    with av.open(draft) as media:
        for frame in media.decode(video=0):
            position = round(frame.time * 1000)
            observed_times.append(position)
            gray = frame.to_ndarray(format="gray")
            if position < mask["end_ms"]:
                x = 400 + round(min(position, 500) * 240 / 500)
                assert int(gray[140:160, x + 20 : x + 40].max()) <= 3
                assert int(gray[130:140, 130:140].min()) >= 240
            else:
                assert int(gray.max()) <= 3
    assert len({b - a for a, b in zip(observed_times, observed_times[1:], strict=False)}) > 1
    assert client.post(url + "/export", headers=auth, json={"version": 2}).status_code == 409
