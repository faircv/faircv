"""Cifratura dei PDF dei CV (Fernet, AES-128 + HMAC)."""
from cryptography.fernet import Fernet

from ..config import get_settings


def _fernet() -> Fernet:
    key = get_settings().cv_encryption_key
    if not key:
        raise RuntimeError("CV_ENCRYPTION_KEY mancante nel file .env (vedi .env.example)")
    return Fernet(key.encode())


def encrypt(data: bytes) -> bytes:
    return _fernet().encrypt(data)


def decrypt(token: bytes) -> bytes:
    return _fernet().decrypt(token)
