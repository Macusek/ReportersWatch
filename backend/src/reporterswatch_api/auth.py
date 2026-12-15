import hmac
import secrets
import threading
import time

import pyotp
from fastapi import HTTPException, Request
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from .config import Settings
from .models import AuditEvent, AuthSession, LoginThrottle, Role, User
from .schemas import LoginRequest, SessionResponse, UserResponse
from .security import (
    csrf_token,
    decrypt_totp,
    hash_password,
    key_bytes,
    token_hash,
    verify_password,
)

LOGIN_LOCK = threading.Lock()
DUMMY_PASSWORD_HASH = hash_password(secrets.token_urlsafe(32))


def audit(db: Session, action: str, result: str, actor=None, object_id=None, details=None) -> None:
    db.add(
        AuditEvent(
            action=action, result=result, actor_id=actor, object_id=object_id, details=details
        )
    )


def test_mode(settings: Settings, request: Request) -> bool:
    return (
        settings.enable_test_account
        and settings.env == "test"
        and request.url.hostname
        in {
            "127.0.0.1",
            "localhost",
            "::1",
        }
    )


def test_account_allowed(settings: Settings, request: Request, user: User) -> bool:
    return (
        test_mode(settings, request)
        and user.login == "test"
        and user.role == Role.EDITOR
        and not user.mfa_enabled
    )


def synthetic_clip_allowed(settings: Settings, request: Request, user: User) -> bool:
    return settings.uat_synthetic_clips and test_account_allowed(settings, request, user)


def seed_test_account(db: Session) -> None:
    user = db.scalar(select(User).where(User.login == "test"))
    if user is None:
        db.add(
            User(
                login="test",
                role=Role.EDITOR,
                active=True,
                mfa_enabled=False,
                password_hash=hash_password("test"),
            )
        )
        db.commit()
    elif (
        user.role != Role.EDITOR
        or user.mfa_enabled
        or not verify_password("test", user.password_hash)
    ):
        raise ValueError("Dedicated test account configuration conflicts with an existing user")


def login(
    db: Session, settings: Settings, body: LoginRequest, client: str, request: Request | None = None
) -> tuple[str, User]:
    key = key_bytes(settings)
    now = int(time.time())
    buckets = [token_hash("login:" + body.login.lower()), token_hash("client:" + client)]
    with LOGIN_LOCK:
        for bucket in buckets:
            attempt = db.get(LoginThrottle, bucket)
            if attempt and attempt.reset_epoch > now and attempt.failures >= 5:
                raise HTTPException(429, "Za dużo prób logowania. Spróbuj ponownie później.")
        user = db.scalar(select(User).where(User.login == body.login))
        password_ok = verify_password(
            body.password.get_secret_value(), user.password_hash if user else DUMMY_PASSWORD_HASH
        )
        counter = None
        if (
            user
            and password_ok
            and user.active
            and user.mfa_enabled
            and user.totp_ciphertext
            and body.totp
        ):
            try:
                totp = pyotp.TOTP(decrypt_totp(user.totp_ciphertext, key))
                for step in (now // 30, now // 30 - 1, now // 30 + 1):
                    if hmac.compare_digest(totp.at(step * 30), body.totp.get_secret_value()):
                        counter = step
                        break
            except Exception:
                counter = None
        accepted = bool(
            user
            and password_ok
            and user.active
            and request
            and test_account_allowed(settings, request, user)
        )
        if counter is not None:
            result = db.execute(
                update(User)
                .where(User.id == user.id, User.last_totp_counter < counter)
                .values(last_totp_counter=counter)
            )
            accepted = result.rowcount == 1
        if not accepted:
            for bucket in buckets:
                attempt = db.get(LoginThrottle, bucket)
                if attempt is None:
                    db.add(LoginThrottle(bucket=bucket, failures=1, reset_epoch=now + 300))
                elif attempt.reset_epoch <= now:
                    attempt.failures = 1
                    attempt.reset_epoch = now + 300
                else:
                    attempt.failures += 1
            audit(db, "LOGIN", "DENIED", user.id if user else None)
            db.commit()
            raise HTTPException(401, "Nieprawidłowe dane logowania lub kod MFA.")
        db.execute(delete(LoginThrottle).where(LoginThrottle.bucket == buckets[0]))
        token = secrets.token_urlsafe(32)
        db.add(
            AuthSession(
                token_hash=token_hash(token),
                user_id=user.id,
                expires_epoch=now + settings.session_seconds,
            )
        )
        audit(db, "LOGIN", "SUCCESS", user.id)
        db.commit()
        return token, user


def identity(request: Request, db: Session) -> tuple[User, str]:
    token = request.cookies.get("rw_session", "")
    if not token or len(token) > 100:
        raise HTTPException(401, "Wymagana sesja MFA.")
    session = db.get(AuthSession, token_hash(token))
    if not session or session.expires_epoch <= int(time.time()):
        raise HTTPException(401, "Sesja wygasła lub jest nieprawidłowa.")
    user = db.get(User, session.user_id)
    if (
        not user
        or not user.active
        or (
            not user.mfa_enabled
            and not test_account_allowed(request.app.state.settings, request, user)
        )
    ):
        raise HTTPException(401, "Sesja jest nieprawidłowa.")
    return user, token


def require_csrf(request: Request, token: str, settings: Settings) -> None:
    supplied = request.headers.get("X-CSRF-Token", "")
    try:
        expected = csrf_token(token, key_bytes(settings))
    except ValueError:
        raise HTTPException(503, "Lokalna konfiguracja bezpieczeństwa jest niedostępna.") from None
    if not hmac.compare_digest(supplied.encode("utf-8"), expected.encode("ascii")):
        raise HTTPException(403, "Nieprawidłowy token CSRF.")


def session_response(user: User, token: str, settings: Settings) -> SessionResponse:
    return SessionResponse(
        user=UserResponse.model_validate(user), csrf_token=csrf_token(token, key_bytes(settings))
    )
