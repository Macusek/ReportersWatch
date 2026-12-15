import base64
import json
import os
import secrets
from pathlib import Path

import pyotp
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session

from reporterswatch_api.config import Settings
from reporterswatch_api.dev_accounts import seed_accounts
from reporterswatch_api.models import Role, User
from reporterswatch_api.security import decrypt_totp, key_bytes, verify_password


def run_migration(url, monkeypatch):
    monkeypatch.setenv("RW_ENV", "test")
    monkeypatch.setenv("RW_DATABASE_URL", url)
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "head")
    engine = create_engine(url)
    assert set(inspect(engine).get_table_names()) == {
        "alembic_version",
        "users",
        "media_jobs",
        "audit_events",
        "auth_sessions",
        "login_throttle",
        "retention_policy",
    }
    return config, engine


def test_initial_migration_and_dev_accounts(tmp_path, monkeypatch):
    config, engine = run_migration(f"sqlite:///{tmp_path / 'schema.db'}", monkeypatch)
    secret = pyotp.random_base32()
    password = secrets.token_urlsafe(24)
    accounts = tmp_path / "accounts.json"
    accounts.write_text(
        json.dumps(
            {
                "accounts": [
                    {
                        "login": "demo-editor",
                        "role": "EDITOR",
                        "password": password,
                        "totp_secret": secret,
                    }
                ]
            }
        )
    )
    settings = Settings(
        env="dev",
        enable_dev_accounts=True,
        database_url="postgresql+psycopg://localhost/test",
        dev_accounts_file=accounts,
        encryption_key=base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
    )
    with Session(engine) as db:
        db.add(User(login="demo-editor", role=Role.EDITOR, active=False, mfa_enabled=False))
        db.commit()
        with pytest.raises(ValueError):
            seed_accounts(
                Settings(
                    env="dev",
                    enable_dev_accounts=False,
                    database_url="postgresql+psycopg://localhost/test",
                ),
                db,
            )
        assert seed_accounts(settings, db) == 1
        assert seed_accounts(settings, db) == 0
        user = db.scalar(select(User))
        assert user.active and user.mfa_enabled and verify_password(password, user.password_hash)
        assert decrypt_totp(user.totp_ciphertext, key_bytes(settings)) == secret
        assert user.totp_ciphertext != secret
    engine.dispose()
    command.downgrade(config, "base")
    engine = create_engine(f"sqlite:///{tmp_path / 'schema.db'}")
    assert inspect(engine).get_table_names() == ["alembic_version"]
    engine.dispose()


@pytest.mark.skipif(
    not os.environ.get("RW_TEST_DATABASE_URL"),
    reason="RW_TEST_DATABASE_URL not set; requires disposable PostgreSQL",
)
def test_postgresql_migration(monkeypatch):
    url = os.environ["RW_TEST_DATABASE_URL"]
    assert url.startswith("postgresql+psycopg://")
    _, engine = run_migration(url, monkeypatch)
    from reporterswatch_api.database import check_database

    assert check_database(engine)
    engine.dispose()


def test_upgrade_from_sprint01_preserves_existing_account(tmp_path, monkeypatch):
    import uuid
    from datetime import UTC, datetime

    from sqlalchemy import text

    url = f"sqlite:///{tmp_path / 'upgrade.db'}"
    monkeypatch.setenv("RW_ENV", "test")
    monkeypatch.setenv("RW_DATABASE_URL", url)
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "9f6b17364382")
    engine = create_engine(url)
    account_id = uuid.uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users (id,login,role,password_hash,mfa_enabled,active,created_at) "
                "VALUES (:id,:login,:role,NULL,false,false,:created_at)"
            ),
            {
                "id": account_id.hex,
                "login": "existing-disabled",
                "role": "EDITOR",
                "created_at": datetime.now(UTC),
            },
        )
    engine.dispose()
    command.upgrade(config, "head")
    engine = create_engine(url)
    with Session(engine) as db:
        user = db.get(User, account_id)
        assert user.login == "existing-disabled" and not user.active
        assert user.last_totp_counter == -1 and user.totp_ciphertext is None
    engine.dispose()
