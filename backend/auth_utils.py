"""JWT-based auth utilities."""

from datetime import datetime, timedelta, UTC
from typing import Optional

from fastapi import Cookie, HTTPException, status
import jwt

from backend.config import get_settings

ALGORITHM = "HS256"
EXPIRE_DAYS = 30


def create_token(user_id: str) -> str:
    payload = {
        "sub": user_id,
        "exp": datetime.now(UTC) + timedelta(days=EXPIRE_DAYS),
    }
    return jwt.encode(payload, get_settings().secret_key, algorithm=ALGORITHM)


def decode_token(token: str) -> Optional[str]:
    try:
        payload = jwt.decode(token, get_settings().secret_key, algorithms=[ALGORITHM])
        return payload.get("sub")
    except Exception:
        return None


def get_current_user_id(uid: Optional[str] = Cookie(default=None)) -> str:
    if not uid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not logged in")
    user_id = decode_token(uid)
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session")
    return user_id


def get_optional_user_id(uid: Optional[str] = Cookie(default=None)) -> Optional[str]:
    if not uid:
        return None
    return decode_token(uid)
