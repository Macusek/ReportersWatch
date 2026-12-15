"""Create ignored local dev credentials without displaying or rotating secrets."""

import argparse
import base64
import json
import os
import secrets
from pathlib import Path


def write_private(path: Path, content: str, *, replace: bool = False) -> None:
    temporary = path.with_name(path.name + "." + secrets.token_hex(8) + ".tmp")
    target = temporary if replace else path
    descriptor = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
        if replace:
            os.replace(temporary, path)
    finally:
        if replace:
            temporary.unlink(missing_ok=True)


def configure(root: Path) -> None:
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    destination = root / ".env"
    original = destination.read_text("utf-8") if destination.exists() else ""
    values = dict(
        line.split("=", 1)
        for line in original.splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    )
    additions: list[str] = []
    if not values.get("RW_DEV_DB_PASSWORD"):
        if "RW_DEV_DB_PASSWORD" in values:
            raise ValueError(
                "Empty existing DB password: configure it locally; no reset performed"
            )
        additions.append(f"RW_DEV_DB_PASSWORD={secrets.token_urlsafe(36)}")
    if values.get("RW_ENCRYPTION_KEY"):
        try:
            decoded = base64.urlsafe_b64decode(values["RW_ENCRYPTION_KEY"])
        except (ValueError, TypeError):
            decoded = b""
        if len(decoded) != 32:
            raise ValueError(
                "Existing encryption key is invalid; refusing automatic rotation"
            )
    else:
        if "RW_ENCRYPTION_KEY" in values:
            raise ValueError(
                "Empty existing encryption key: refusing automatic rotation"
            )
        additions.append(
            "RW_ENCRYPTION_KEY="
            + base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
        )
    if additions:
        content = (
            original.rstrip() + "\n"
            if original
            else "# Private local dev configuration.\n"
        )
        content += "\n".join(additions) + "\n"
        write_private(destination, content, replace=destination.exists())

    private_dir = root / "secrets"
    private_dir.mkdir(mode=0o700, exist_ok=True)
    credentials = private_dir / "demo-accounts.json"
    expected = {
        "demo-editor": "EDITOR",
        "demo-admin": "ADMIN",
        "demo-original_recovery": "ORIGINAL_RECOVERY",
    }
    if credentials.exists():
        existing = json.loads(credentials.read_text("utf-8"))
        accounts = existing.get("accounts", [])
        if not isinstance(accounts, list) or len(accounts) != 3:
            raise ValueError(
                "Existing dev accounts invalid; no credentials were replaced"
            )
        if {
            account.get("login"): account.get("role") for account in accounts
        } != expected:
            raise ValueError(
                "Existing dev account roles invalid; no credentials were replaced"
            )
        for account in accounts:
            if not isinstance(account.get("password"), str) or not account["password"]:
                raise ValueError("Existing dev account password missing")
            try:
                if len(base64.b32decode(account["totp_secret"])) < 20:
                    raise ValueError
            except (KeyError, ValueError, TypeError):
                raise ValueError("Existing dev TOTP reference invalid") from None
    else:
        accounts = [
            {
                "login": login,
                "role": role,
                "password": secrets.token_urlsafe(24),
                "totp_secret": base64.b32encode(secrets.token_bytes(20)).decode(),
            }
            for login, role in expected.items()
        ]
        write_private(credentials, json.dumps({"accounts": accounts}, indent=2) + "\n")
    print(
        "Dev configuration ready. Existing DB password, encryption key and accounts preserved."
    )
    print(
        "Private .env and secrets/demo-accounts.json are ignored by Git; no secret displayed."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--directory", type=Path, default=Path(__file__).resolve().parents[1]
    )
    configure(parser.parse_args().directory)


if __name__ == "__main__":
    main()
