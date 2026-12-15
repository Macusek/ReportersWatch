from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.orm import Session
from test_auth_import import ROOT, sign_in, upload
from test_auth_import import api as api

from reporterswatch_api.importer import material_display_name
from reporterswatch_api.models import MediaJob
from reporterswatch_api.retention import sweep_expired


def test_display_name_strips_paths_and_control_characters():
    assert material_display_name("C:\\folder/notes\\Żółć\u202e\n.mp4") == "Żółć.mp4"
    assert material_display_name("../..") is None
    assert len(material_display_name("a" * 250)) == 160


def test_display_name_in_authorized_responses_only_until_retention(api):
    client, app, _ = api
    auth = sign_in(api)
    sample = (ROOT / "demo_data/synthetic.mp4").read_bytes()
    assert upload(client, auth, "folder/test.mp4", sample).status_code == 422
    result = upload(client, auth, "test.mp4", sample)
    assert result.status_code == 201
    expected = result.json()
    assert expected["display_name"] == "test.mp4"
    url = f"/jobs/{expected['id']}"
    assert client.get(url).json()["display_name"] == "test.mp4"
    assert client.get("/jobs").json()["items"][0]["display_name"] == "test.mp4"
    with Session(app.state.engine) as db:
        job = db.get(MediaJob, UUID(expected["id"]))
        job.created_at = datetime.now(UTC) - timedelta(days=1)
        job.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert client.get(url).json()["display_name"] is None
    sweep_expired(app.state.settings, safety_check=lambda _: True)
    with Session(app.state.engine) as db:
        assert db.get(MediaJob, UUID(expected["id"])).display_name is None
