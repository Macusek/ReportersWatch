"""Local cryptography. No raw credentials are logged or returned."""

import base64
import hashlib
import hmac
import secrets
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import Settings


def key_bytes(settings: Settings) -> bytes:
    try:
        value = settings.encryption_key.get_secret_value() if settings.encryption_key else ""
        key = base64.b64decode(value, altchars=b"-_", validate=True)
        if len(key) != 32:
            raise ValueError
        return key
    except Exception:
        raise ValueError("Local encryption key is unavailable or invalid") from None


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)
    return "scrypt$" + salt.hex() + "$" + digest.hex()


def verify_password(password: str, stored: str | None) -> bool:
    try:
        algorithm, salt, digest = (stored or "").split("$")
        if algorithm != "scrypt":
            return False
        result = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
        return hmac.compare_digest(result.hex(), digest)
    except (ValueError, TypeError):
        return False


def encrypt_totp(secret: str, key: bytes) -> str:
    nonce = secrets.token_bytes(12)
    return base64.urlsafe_b64encode(
        nonce + AESGCM(key).encrypt(nonce, secret.encode(), b"reporterswatch-totp-v1")
    ).decode()


def decrypt_totp(value: str, key: bytes) -> str:
    raw = base64.urlsafe_b64decode(value)
    return AESGCM(key).decrypt(raw[:12], raw[12:], b"reporterswatch-totp-v1").decode()


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def csrf_token(token: str, key: bytes) -> str:
    return hmac.new(key, b"csrf:" + token.encode(), hashlib.sha256).hexdigest()


def encrypt_original(source: Path, destination: Path, key: bytes, job_id: str) -> str:
    """Only authenticated ciphertext reaches persistent disk. Caller removes partial files."""
    nonce = secrets.token_bytes(12)
    cipher = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
    cipher.authenticate_additional_data(job_id.encode())
    checksum = hashlib.sha256()
    with source.open("rb") as original, destination.open("xb") as output:
        output.write(b"RW01" + nonce)
        while chunk := original.read(1024 * 1024):
            checksum.update(chunk)
            output.write(cipher.update(chunk))
        output.write(cipher.finalize())
        output.write(cipher.tag)
    return checksum.hexdigest()


def decrypt_verified(source: Path, destination: Path, key: bytes, aad: str) -> None:
    """Decrypt only to verified tmpfs; no caller may consume output before final tag passes."""
    try:
        with source.open("rb") as encrypted:
            header = encrypted.read(16)
            if len(header) != 16 or header[:4] != b"RW01":
                raise ValueError("Invalid encrypted object")
            encrypted.seek(0, 2)
            size = encrypted.tell()
            if size < 32:
                raise ValueError("Invalid encrypted object")
            encrypted.seek(-16, 2)
            tag = encrypted.read(16)
            encrypted.seek(16)
            decoder = Cipher(algorithms.AES(key), modes.GCM(header[4:], tag)).decryptor()
            decoder.authenticate_additional_data(aad.encode())
            remaining = size - 32
            with destination.open("xb") as output:
                while remaining:
                    chunk = encrypted.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise ValueError("Invalid encrypted object")
                    remaining -= len(chunk)
                    output.write(decoder.update(chunk))
                output.write(decoder.finalize())
    except Exception:
        destination.unlink(missing_ok=True)
        raise ValueError("Encrypted object authentication failed") from None
