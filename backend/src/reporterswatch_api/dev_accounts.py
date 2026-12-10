"""Idempotent local dev bootstrap. Never print credentials or TOTP seeds."""

import json

import pyotp
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import Settings
from .database import create_database
from .models import Role, User
from .security import encrypt_totp, hash_password, key_bytes


class DevAccount(BaseModel):
    login: str = Field(min_length=1, max_length=100)
    role: Role
    password: SecretStr = Field(min_length=12, max_length=1024)
    totp_secret: SecretStr


class DevAccounts(BaseModel):
    accounts: list[DevAccount] = Field(min_length=1, max_length=20)


def seed_accounts(settings: Settings, session: Session) -> int:
    if settings.env != "dev" or not settings.enable_dev_accounts:
        raise ValueError("Dev bootstrap is disabled")
    if not settings.dev_accounts_file:
        raise ValueError("Local dev accounts file is required")
    try:
        accounts = DevAccounts.model_validate(
            json.loads(settings.dev_accounts_file.read_text("utf-8"))
        )
        for account in accounts.accounts:
            pyotp.TOTP(account.totp_secret.get_secret_value()).now()
    except Exception:
        raise ValueError("Invalid local dev account configuration") from None
    key = key_bytes(settings)
    changed = 0
    for account in accounts.accounts:
        user = session.scalar(select(User).where(User.login == account.login))
        if user is not None and user.active:
            continue
        if user is None:
            user = User(login=account.login, role=account.role)
            session.add(user)
        user.role = account.role
        user.password_hash = hash_password(account.password.get_secret_value())
        user.totp_ciphertext = encrypt_totp(account.totp_secret.get_secret_value(), key)
        user.last_totp_counter = -1
        user.mfa_enabled = True
        user.active = True
        changed += 1
    session.commit()
    return changed


if __name__ == "__main__":
    config = Settings()
    engine = create_database(config)
    try:
        with Session(engine) as session:
            seed_accounts(config, session)
        print("Local dev bootstrap completed")
    finally:
        engine.dispose()
