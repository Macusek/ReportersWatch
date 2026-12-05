import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from reporterswatch_api.config import Settings
from reporterswatch_api.dev_accounts import seed_accounts
from reporterswatch_api.models import User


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
    }
    return config, engine


def test_initial_migration_and_dev_accounts(tmp_path, monkeypatch):
    config, engine = run_migration(f"sqlite:///{tmp_path / 'schema.db'}", monkeypatch)
    with Session(engine) as session:
        with pytest.raises(ValueError):
            seed_accounts(Settings(env="dev", enable_dev_accounts=False), session)
        settings = Settings(
            env="dev",
            enable_dev_accounts=True,
            database_url="postgresql+psycopg://example:dev-only@localhost/test",
        )
        assert seed_accounts(settings, session) == 3
        assert seed_accounts(settings, session) == 0
        assert all(
            not user.active and not user.mfa_enabled and user.password_hash is None
            for user in session.query(User).all()
        )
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
    """Run only against a dedicated disposable test DB; leaves schema at head."""
    url = os.environ["RW_TEST_DATABASE_URL"]
    assert url.startswith("postgresql+psycopg://")
    _, engine = run_migration(url, monkeypatch)
    from reporterswatch_api.database import check_database

    assert check_database(engine)
    engine.dispose()
