import os
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Header, HTTPException

def _fernet():
    key = os.getenv("ROUTER_ENCRYPTION_KEY")
    if not key:
        raise RuntimeError("ROUTER_ENCRYPTION_KEY is missing from .env")
    try:
        return Fernet(key.encode("utf-8"))
    except Exception as exc:
        raise RuntimeError("ROUTER_ENCRYPTION_KEY is invalid") from exc

def encrypt_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode("utf-8")).decode("utf-8")

def decrypt_secret(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError("Stored provider key cannot be decrypted; check ROUTER_ENCRYPTION_KEY") from exc

def require_admin(x_admin_key: str | None = Header(default=None)):
    expected = os.getenv("ROUTER_ADMIN_KEY")
    if not expected:
        raise HTTPException(status_code=503, detail="Management API admin key is not configured")
    if not x_admin_key or x_admin_key != expected:
        raise HTTPException(status_code=401, detail="Invalid or missing admin key")
    return True
