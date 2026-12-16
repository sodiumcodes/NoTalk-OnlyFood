"""JWT and password helpers for per-cafe staff authentication."""
import base64
import hashlib
import hmac
import json
import secrets
import time
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from app.core.config import settings
from app.database.connection import get_db
from app.database.models import StaffUser

_OLD_DEFAULT_JWT_SECRET = "dev-staff-jwt-secret-change-in-prod"
_MIN_JWT_SECRET_LENGTH = 32


def is_jwt_secret_valid(secret: str | None) -> bool:
    """Return True only when JWT_SECRET_KEY is configured, non-default, and at least 32 chars."""
    if not secret or secret == _OLD_DEFAULT_JWT_SECRET:
        return False
    return len(secret) >= _MIN_JWT_SECRET_LENGTH


def _require_jwt_secret() -> str:
    """Return a validated JWT signing secret or raise RuntimeError."""
    secret = settings.JWT_SECRET_KEY
    if not is_jwt_secret_valid(secret):
        raise RuntimeError(
            "JWT_SECRET_KEY must be set to a strong secret of at least 32 characters."
        )
    return secret  # type: ignore[return-value]


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def hash_password(password: str) -> str:
    """Hash a staff password using scrypt with a random salt."""
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt.encode("utf-8"), n=16384, r=8, p=1)
    return f"{salt}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored scrypt hash in constant time."""
    if "$" not in stored_hash:
        return False
    salt, expected_hex = stored_hash.split("$", 1)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt.encode("utf-8"), n=16384, r=8, p=1)
    return hmac.compare_digest(digest.hex(), expected_hex)


def create_staff_token(username: str, cafe_id: str) -> str:
    """Create a signed HS256 JWT scoped to a single cafe."""
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    now = int(time.time())
    payload_data = {
        "sub": username,
        "cafe_id": cafe_id,
        "iat": now,
        "exp": now + settings.JWT_EXPIRE_MINUTES * 60,
    }
    payload = _b64url_encode(json.dumps(payload_data, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header}.{payload}".encode("ascii")
    secret = _require_jwt_secret()
    sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64url_encode(sig)}"


def decode_staff_token(token: str) -> dict:
    """Decode and validate an HS256 staff JWT."""
    secret = _require_jwt_secret()
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Invalid token format.")
    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    if not hmac.compare_digest(_b64url_decode(sig_b64), expected_sig):
        raise ValueError("Invalid token signature.")
    payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    if int(payload.get("exp", 0)) < int(time.time()):
        raise ValueError("Token expired.")
    if not payload.get("cafe_id") or not payload.get("sub"):
        raise ValueError("Missing required token claims.")
    return payload


def verify_staff_token(authorization: str | None = Header(default=None, alias="Authorization")) -> str:
    """Extract and verify the staff Bearer JWT and return its scoped cafe_id."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid staff authorization header.",
        )
    token = authorization[len("Bearer "):].strip()
    try:
        payload = decode_staff_token(token)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired staff token.",
        )
    return str(payload["cafe_id"])


def _staff_claims(authorization: str | None) -> dict:
    """Verify the Bearer header and return the token payload, raising 401 on any problem."""
    cafe_id = verify_staff_token(authorization)
    payload = decode_staff_token(authorization[len("Bearer "):].strip())
    return {"sub": str(payload["sub"]), "cafe_id": cafe_id}


def get_staff_cafe_id(
    authorization: str | None = Header(default=None, alias="Authorization"),
    db=Depends(get_db),
) -> str:
    """Return the cafe the signed-in staff user belongs to, read from the database on every request.

    The token alone is not trusted for scope: the account must still exist and its cafe must match
    the token's cafe_id, so a deleted or moved account loses access immediately.
    """
    claims = _staff_claims(authorization)
    user = db.scalar(select(StaffUser).where(StaffUser.username == claims["sub"]))
    if user is None or user.cafe_id != claims["cafe_id"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired staff token.",
        )
    return user.cafe_id
