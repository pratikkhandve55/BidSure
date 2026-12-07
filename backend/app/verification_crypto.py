"""Encryption for stored identity fields and keyed lookup digests."""

import base64
import hashlib
import hmac
import json
import os
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from .db import DATA, MODE


@lru_cache(maxsize=1)
def _key() -> bytes:
    configured = os.getenv("VERIFICATION_ENCRYPTION_KEY")
    if configured:
        key = configured.encode("ascii")
    elif MODE == "live":
        raise RuntimeError(
            "Set VERIFICATION_ENCRYPTION_KEY before starting live document verification"
        )
    else:
        key_path = DATA / ".verification-encryption-key"
        if not key_path.exists():
            DATA.mkdir(parents=True, exist_ok=True)
            generated = Fernet.generate_key()
            try:
                with key_path.open("xb") as key_file:
                    key_file.write(generated)
                key_path.chmod(0o600)
            except FileExistsError:
                pass
        key = key_path.read_bytes().strip()
    Fernet(key)
    return key


@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    return Fernet(_key())


def encrypt_fields(fields: dict[str, object]) -> str:
    payload = json.dumps(fields, ensure_ascii=False, separators=(",", ":"))
    return _fernet().encrypt(payload.encode("utf-8")).decode("ascii")


def decrypt_fields(value: str) -> dict[str, object]:
    try:
        payload = _fernet().decrypt(value.encode("ascii"))
        decoded = json.loads(payload)
    except (InvalidToken, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Stored verification fields could not be decrypted") from exc
    if not isinstance(decoded, dict):
        raise ValueError("Stored verification fields have an invalid format")
    return decoded


def ensure_encryption_ready() -> None:
    """Fail at startup if live mode lacks a valid encryption key."""
    _fernet()


def identifier_digest(document_type: str, identifier: str) -> str:
    normalized = "".join(identifier.upper().split())
    raw_key = base64.urlsafe_b64decode(_key())
    index_key = hmac.new(
        raw_key, b"bidsure-verification-index-v1", hashlib.sha256
    ).digest()
    value = f"{document_type.upper()}:{normalized}".encode("utf-8")
    return hmac.new(index_key, value, hashlib.sha256).hexdigest()
