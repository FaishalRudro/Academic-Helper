from datetime import datetime, timedelta, timezone
from typing import Optional
import jwt
from jwt.exceptions import InvalidTokenError as JWTError
import bcrypt
from app.core.config import settings


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))

def get_password_hash(password: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode('utf-8'), salt).decode('utf-8')

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    expire = _utcnow() + (expires_delta or timedelta(minutes=15))
    # Tag as an access token so get_current_user can reject other token types
    # (e.g. password-reset tokens) being replayed as API credentials.
    to_encode.update({"exp": expire, "type": "access"})
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt


def get_token_ttl_seconds(token: str) -> int:
    """Remaining lifetime of a JWT in seconds (0 if expired/invalid).

    Used to blacklist a token on logout for exactly its remaining validity, so
    the blacklist entry self-evicts when the token would have expired anyway.
    """
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        exp = payload.get("exp")
        if not exp:
            return 0
        return max(int(exp - datetime.utcnow().timestamp()), 0)
    except Exception:  # noqa: BLE001
        return 0
