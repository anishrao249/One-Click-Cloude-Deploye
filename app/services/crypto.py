"""Encryption at rest for AWS credentials and sensitive environment variables (Fernet, key-rotation ready)."""
from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from flask import current_app


class CryptoError(RuntimeError):
    pass


def _fernet() -> MultiFernet:
    keys = [k.strip() for k in current_app.config.get("FERNET_KEYS", "").split(",") if k.strip()]
    if not keys:
        raise CryptoError("DEPLOYEASE_FERNET_KEYS is not set. Run `python scripts/init_env.py`.")
    return MultiFernet([Fernet(k.encode()) for k in keys])


def encrypt(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise CryptoError("Stored secret cannot be decrypted with the configured keys.") from exc


def mask(value: str, keep: int = 4) -> str:
    if not value:
        return ""
    return "•" * 8 + value[-keep:]
