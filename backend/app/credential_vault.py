"""Authenticated encryption for external provider credentials."""

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, status

from app.settings import INTEGRATION_ENCRYPTION_KEY


def _fernet() -> Fernet:
    if not INTEGRATION_ENCRYPTION_KEY:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Integration credential storage is not configured on the server.",
        )
    try:
        return Fernet(INTEGRATION_ENCRYPTION_KEY.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Integration credential storage is not configured on the server.",
        ) from None


def credential_encryption_ready() -> bool:
    """Return only whether a valid server-side encryption key is configured."""
    try:
        _fernet()
    except HTTPException:
        return False
    return True


def encrypt_credentials(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_credentials(ciphertext: str) -> str:
    try:
        return _fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Stored integration credentials cannot be decrypted. Reconnect this integration.",
        ) from None
