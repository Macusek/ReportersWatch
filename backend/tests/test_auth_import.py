import base64
import secrets
import time
from pathlib import Path

import pyotp
import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from reporterswatch_api.config import Settings
from reporterswatch_api.main import create_app
from reporterswatch_api.models import AuditEvent, AuthSession, Base, MediaJob, Role, User
from reporterswatch_api.security import encrypt_totp, hash_password, key_bytes, token_hash

ROOT = Path(__file__).resolve().parents[2]


class PrivateCredentials(dict):
    def __repr__(self):
        return "<ephemeral synthetic credentials redacted>"


@pytest.fixture
def api(tmp_path):
    settings = Settings(
        env="test",
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        encryption_key=base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
        storage_dir=tmp_path / "encrypted",
        temp_dir=tmp_path / "raw",
    )
    settings.temp_dir.mkdir()
    queued = []

    def enqueue(settings, job_id):
        queued.append(job_id)

    app = create_app(settings, temp_safety_check=lambda _: True, enqueue=enqueue)
    app.state.queued = queued
    Base.metadata.create_all(app.state.engine)
    credentials = PrivateCredentials()
    with Session(app.state.engine) as db:
        for name, role in [
            ("editor", Role.EDITOR),
            ("other", Role.EDITOR),
            ("admin", Role.ADMIN),
            ("recovery", Role.ORIGINAL_RECOVERY),
        ]:
            secret = pyotp.random_base32()
            password = secrets.token_urlsafe(24)
            db.add(
                User(
                    login=name,
                    role=role,
                    active=True,
                    mfa_enabled=True,
                    password_hash=hash_password(password),
                    totp_ciphertext=encrypt_totp(secret, key_bytes(settings)),
                )
            )
            credentials[name] = {
                "login": name,
                "password": password,
                "totp": pyotp.TOTP(secret).now(),
            }
        db.commit()
    with TestClient(app) as client:
        yield client, app, credentials


def sign_in(api, name="editor"):
    client, _, credentials = api
    response = client.post("/auth/login", json=credentials[name])
    assert response.status_code == 200, response.text
    return {"X-CSRF-Token": response.json()["csrf_token"]}


def upload(
    client,
    headers,
    name="synthetic.mp4",
    content=b"dummy",
    features=("FACE",),
    profile="demo-reporter",
):
    fields = [("file", (name, content, "application/octet-stream"))]
    fields += [("features", (None, value)) for value in features]
    if profile:
        fields.append(("reporter_profile_id", (None, profile)))
    return client.post("/jobs", headers=headers, files=fields)


def test_mfa_required_bad_password_bad_code_and_success(api):
    client, app, credentials = api
    value = credentials["editor"]
    for payload in (
        {"login": value["login"], "password": value["password"]},
        {**value, "password": "incorrect"},
        {**value, "totp": "invalid"},
    ):
        response = client.post("/auth/login", json=payload)
        assert response.status_code in (401, 422)
        assert "rw_session" not in response.cookies
        assert value["password"] not in response.text and value["totp"] not in response.text
    response = client.post("/auth/login", json=value)
    assert response.status_code == 200
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "max-age=3600" in cookie
    assert client.get("/auth/me").json()["user"]["role"] == "EDITOR"
    raw = client.cookies["rw_session"]
    with Session(app.state.engine) as db:
        session = db.scalar(select(AuthSession))
        user = db.scalar(select(User).where(User.login == "editor"))
        assert session.token_hash == token_hash(raw) and session.token_hash != raw
        assert user.password_hash.startswith("scrypt$") and user.password_hash != value["password"]
        assert user.totp_ciphertext not in response.text
        assert db.scalar(select(AuditEvent).where(AuditEvent.result == "SUCCESS")) is not None


def test_totp_replay_session_expiry_logout_and_csrf(api):
    client, app, credentials = api
    headers = sign_in(api)
    assert client.post("/auth/login", json=credentials["editor"]).status_code == 401
    assert client.post("/auth/logout").status_code == 403
    assert client.post("/auth/logout", headers={"X-CSRF-Token": "wrong"}).status_code == 403
    assert client.post("/auth/logout", headers=headers).status_code == 204
    assert client.get("/auth/me").status_code == 401
    headers = sign_in(api, "other")
    with Session(app.state.engine) as db:
        session = db.get(AuthSession, token_hash(client.cookies["rw_session"]))
        session.expires_epoch = int(time.time()) - 1
        db.commit()
    assert client.get("/auth/me").status_code == 401
    assert client.post("/auth/logout", headers=headers).status_code == 401


def test_rate_limit_and_large_login_and_cross_origin(api):
    client, _, credentials = api
    wrong = {**credentials["editor"], "password": "wrong"}
    assert (
        client.post(
            "/auth/login", json=wrong, headers={"Origin": "https://external.invalid"}
        ).status_code
        == 403
    )
    assert client.post("/auth/login", content=b"x" * 17000).status_code == 413
    for _ in range(5):
        assert client.post("/auth/login", json=wrong).status_code == 401
    assert client.post("/auth/login", json=credentials["editor"]).status_code == 429


def test_auth_roles_csrf_no_original_routes(api):
    client, _, _ = api
    assert client.get("/jobs").status_code == 401
    assert upload(client, {}).status_code == 401
    assert client.get("/reporter-profiles").status_code == 401
    sign_in(api)
    assert client.get("/reporter-profiles").json()["items"][0]["is_placeholder"] is True
    assert upload(client, {}).status_code == 403
    headers = sign_in(api, "recovery")
    assert upload(client, headers).status_code == 403
    assert client.get("/jobs").json() == {"items": [], "total": 0}
    assert client.get("/original").status_code == 404
    assert client.get("/jobs/00000000-0000-0000-0000-000000000000/original").status_code == 404


@pytest.mark.parametrize("name", ["synthetic.mp4", "synthetic.mov", "synthetic.mp3"])
def test_real_valid_import_encrypts_and_persists_metadata(api, name):
    client, app, _ = api
    headers = sign_in(api)
    source = (ROOT / "demo_data" / name).read_bytes()
    response = upload(client, headers, name, source, ("FACE", "TEXT", "VOICE"))
    assert response.status_code == 201, response.text
    value = response.json()
    assert value["status"] == "QUEUED" and value["demo"] is True
    assert [entry["status"] for entry in value["status_history"]] == ["NEW", "VALIDATING", "QUEUED"]
    assert app.state.queued == [value["id"]]
    assert value["preview_available"] is False
    assert value["selected_features"] == ["FACE", "TEXT", "VOICE"]
    assert value["reporter_profile_id"] == "demo-reporter"
    assert value["metadata"]["duration_ms"] > 0
    assert value["metadata"]["audio_codec"] in ("aac", "mp3")
    assert "encrypted_object_key" not in value and "checksum" not in value
    assert client.get("/jobs").json()["total"] == 1
    assert client.get("/jobs/" + value["id"]).status_code == 200
    with Session(app.state.engine) as db:
        job = db.scalar(select(MediaJob))
        encrypted = (app.state.settings.storage_dir / job.encrypted_object_key).read_bytes()
        assert encrypted[:4] == b"RW01"
        decoded = AESGCM(key_bytes(app.state.settings)).decrypt(
            encrypted[4:16], encrypted[16:], str(job.id).encode()
        )
        assert decoded == source
        assert source[:100] not in encrypted
        assert job.size_bytes == len(source)
        assert len(job.checksum) == 64
        assert job.media_metadata["duration_ms"] == value["metadata"]["duration_ms"]
    assert list(app.state.settings.temp_dir.iterdir()) == []
    sign_in(api, "other")
    assert client.get("/jobs").json()["total"] == 0
    assert client.get("/jobs/" + value["id"]).status_code == 404
    sign_in(api, "admin")
    assert client.get("/jobs/" + value["id"]).status_code == 200


@pytest.mark.parametrize(
    "filename,features,profile,content",
    [
        ("wrong.mp4", ("FACE",), "demo-reporter", b"not an MP4"),
        ("synthetic.exe", ("FACE",), "demo-reporter", b"not an MP4"),
        ("synthetic.mp4", ("UNKNOWN",), "demo-reporter", b"dummy"),
        ("synthetic.mp4", (), "demo-reporter", b"dummy"),
        ("synthetic.mp4", ("FACE",), "unknown", b"dummy"),
    ],
)
def test_invalid_import_leaves_no_files_or_jobs(api, filename, features, profile, content):
    client, app, _ = api
    response = upload(client, sign_in(api), filename, content, features, profile)
    assert response.status_code == 422, response.text
    assert list(app.state.settings.temp_dir.iterdir()) == []
    assert (
        not app.state.settings.storage_dir.exists()
        or list(app.state.settings.storage_dir.iterdir()) == []
    )
    with Session(app.state.engine) as db:
        assert db.scalar(select(MediaJob)) is None


def test_size_limit_unsafe_temp_and_missing_key_fail_closed(api, monkeypatch):
    client, app, _ = api
    headers = sign_in(api)
    app.state.settings.max_upload_bytes = 1024
    assert upload(client, headers, content=b"x" * 2000).status_code == 413
    app.state.settings.encryption_key = None
    assert upload(client, headers).status_code == 503
    assert list(app.state.settings.temp_dir.iterdir()) == []
    from reporterswatch_api.importer import verified_tmpfs

    assert verified_tmpfs(Path("nonexistent")) is False


def test_processing_and_storage_failure_cleanup(api, monkeypatch):
    client, app, _ = api
    headers = sign_in(api)
    from media_core.probe import MediaError

    def reject(*args):
        raise MediaError("sensitive raw data error")

    monkeypatch.setattr("reporterswatch_api.importer.validate_file", reject)
    response = upload(client, headers)
    assert response.status_code == 422 and "sensitive" not in response.text
    assert list(app.state.settings.temp_dir.iterdir()) == []
    from media_core.models import MediaMetadata

    monkeypatch.setattr(
        "reporterswatch_api.importer.validate_file",
        lambda *args: MediaMetadata(container="mp3", duration_ms=1000, audio_codec="mp3"),
    )

    def fail(source, destination, *args):
        destination.write_bytes(b"ciphertext-partial")
        raise OSError("secret path")

    monkeypatch.setattr("reporterswatch_api.importer.encrypt_original", fail)
    response = upload(client, headers)
    assert response.status_code == 503 and "secret path" not in response.text
    assert list(app.state.settings.temp_dir.iterdir()) == []
    assert not list(app.state.settings.storage_dir.rglob("*.rwenc"))


def test_unsafe_buffer_missing_adapter_busy_lock_and_transaction_failure(api, monkeypatch):
    client, app, _ = api
    headers = sign_in(api)
    unsafe = create_app(app.state.settings, temp_safety_check=lambda _: False)
    with TestClient(unsafe) as denied:
        denied.cookies.update(client.cookies)
        assert upload(denied, headers).status_code == 503
    from reporterswatch_api.importer import IMPORT_LOCK

    IMPORT_LOCK.acquire()
    try:
        assert upload(client, headers).status_code == 429
    finally:
        IMPORT_LOCK.release()
    from media_core.probe import MediaDependencyUnavailable

    def absent(*args):
        raise MediaDependencyUnavailable("private missing path")

    monkeypatch.setattr("reporterswatch_api.importer.validate_file", absent)
    response = upload(client, headers)
    assert response.status_code == 503 and "private" not in response.text
    from media_core.models import MediaMetadata

    monkeypatch.setattr(
        "reporterswatch_api.importer.validate_file",
        lambda *args: MediaMetadata(container="mp3", duration_ms=1000, audio_codec="mp3"),
    )

    def fail_commit(*args):
        raise OSError("private db diagnostic")

    monkeypatch.setattr("sqlalchemy.orm.Session.commit", fail_commit)
    response = upload(client, headers)
    assert response.status_code == 503 and "private" not in response.text
    assert list(app.state.settings.temp_dir.iterdir()) == []
    assert not list(app.state.settings.storage_dir.rglob("*.rwenc"))


def test_openapi_declares_cookie_csrf_and_upload_contract():
    from reporterswatch_api.main import app

    schema = app.openapi()
    assert schema["components"]["securitySchemes"]["SessionCookie"] == {
        "type": "apiKey",
        "in": "cookie",
        "name": "rw_session",
    }
    for path, method in [
        ("/jobs", "get"),
        ("/jobs", "post"),
        ("/auth/me", "get"),
        ("/auth/logout", "post"),
        ("/reporter-profiles", "get"),
    ]:
        operation = schema["paths"][path][method]
        assert operation["security"] == [{"SessionCookie": []}]
    operation = schema["paths"]["/jobs"]["post"]
    assert any(p["name"] == "X-CSRF-Token" and p["required"] for p in operation["parameters"])
    assert {"401", "403", "413", "422", "429", "503"} <= set(operation["responses"])
