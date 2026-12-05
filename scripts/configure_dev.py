"""Create a local ignored dev secret, without displaying or replacing it."""

import os
import secrets
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    destination = root / ".env"
    try:
        descriptor = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        print("Existing .env preserved. No secret was changed.")
        return
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
        stream.write("# Local dev secret. Never commit or share this file.\n")
        stream.write(f"RW_DEV_DB_PASSWORD={secrets.token_urlsafe(36)}\n")
    print("Created ignored .env with a random dev password. No secret displayed.")
    print(
        "Existing PostgreSQL volumes keep their previous credentials; do not delete data."
    )


if __name__ == "__main__":
    main()
