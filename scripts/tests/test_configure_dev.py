import base64
import contextlib
import importlib.util
import io
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "configure_dev", Path(__file__).resolve().parents[1] / "configure_dev.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_generated_secrets_are_private_and_not_rotated(tmp_path):
    tmp_path = tmp_path / "new" / "isolated"
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        module.configure(tmp_path)
    env = (tmp_path / ".env").read_bytes()
    credentials = (tmp_path / "secrets/demo-accounts.json").read_bytes()
    values = dict(
        line.split("=", 1) for line in env.decode().splitlines() if "=" in line
    )
    assert len(base64.urlsafe_b64decode(values["RW_ENCRYPTION_KEY"])) == 32
    accounts = json.loads(credentials)["accounts"]
    assert {account["role"] for account in accounts} == {
        "EDITOR",
        "ADMIN",
        "ORIGINAL_RECOVERY",
    }
    for account in accounts:
        assert len(base64.b32decode(account["totp_secret"])) == 20
        assert account["password"] not in output.getvalue()
        assert account["totp_secret"] not in output.getvalue()
    assert values["RW_ENCRYPTION_KEY"] not in output.getvalue()
    module.configure(tmp_path)
    assert (tmp_path / ".env").read_bytes() == env
    assert (tmp_path / "secrets/demo-accounts.json").read_bytes() == credentials


def test_upgrade_preserves_existing_database_password(tmp_path):
    import secrets

    previous = secrets.token_urlsafe(24)
    (tmp_path / ".env").write_text(f"RW_DEV_DB_PASSWORD={previous}\n")
    module.configure(tmp_path)
    assert (
        (tmp_path / ".env").read_text().startswith(f"RW_DEV_DB_PASSWORD={previous}\n")
    )


def test_invalid_existing_key_is_not_replaced(tmp_path):
    import secrets

    value = (
        f"RW_DEV_DB_PASSWORD={secrets.token_urlsafe(24)}\nRW_ENCRYPTION_KEY=invalid\n"
    )
    (tmp_path / ".env").write_text(value)
    with pytest.raises(ValueError):
        module.configure(tmp_path)
    assert (tmp_path / ".env").read_text() == value
