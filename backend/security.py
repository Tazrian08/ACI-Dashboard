from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, Request, Response, status

from backend.config import SESSION_COOKIE_NAME, SESSION_TTL_DAYS, use_secure_cookies
from backend.db import read_db, write_db
from backend.timeutil import now_utc, now_utc_iso

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, n_s, r_s, p_s, salt_hex, hash_hex = stored_hash.split("$")
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(expected),
        )
        return hmac.compare_digest(derived, expected)
    except (ValueError, TypeError):
        return False


def generate_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def serialize_user(row: sqlite3.Row, include_email: bool = True) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": int(row["id"]),
        "full_name": row["full_name"],
        "designation": row["designation"],
        "role": row["role"],
        "approved": bool(row["approved"]),
    }
    if include_email:
        data["email"] = row["email"]
        data["created_at"] = row["created_at"]
        data["updated_at"] = row["updated_at"]
    return data


def create_session(user_id: int) -> tuple[str, str]:
    token = generate_session_token()
    token_hash = hash_token(token)
    created_at = now_utc_iso()
    expires_at = (now_utc() + timedelta(days=SESSION_TTL_DAYS)).isoformat(timespec="seconds")
    with write_db() as conn:
        conn.execute(
            "DELETE FROM sessions WHERE expires_at <= ?",
            (created_at,),
        )
        conn.execute(
            "INSERT INTO sessions (user_id, token_hash, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (user_id, token_hash, expires_at, created_at),
        )
    return token, expires_at


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=use_secure_cookies(),
        max_age=SESSION_TTL_DAYS * 86400,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
    )


def revoke_session_token(token: str | None) -> None:
    if not token:
        return
    token_hash = hash_token(token)
    with write_db() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))


def revoke_all_user_sessions(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))


def get_current_user(request: Request) -> dict[str, Any]:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in.",
        )
    token_hash = hash_token(token)
    now = now_utc()
    with read_db() as conn:
        row = conn.execute(
            """
            SELECT u.id, u.email, u.full_name, u.designation, u.role, u.approved,
                   u.created_at, u.updated_at, s.expires_at
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session is invalid or has expired. Please sign in again.",
        )
    expires_at = datetime.fromisoformat(row["expires_at"])
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= now:
        revoke_session_token(token)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has expired. Please sign in again.",
        )
    return serialize_user(row, include_email=True)


def require_approved(request: Request) -> dict[str, Any]:
    user = get_current_user(request)
    if not user["approved"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is awaiting manager approval.",
        )
    return user


def require_manager(request: Request) -> dict[str, Any]:
    user = require_approved(request)
    if user["role"] not in ("manager", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Manager or administrator permission is required.",
        )
    return user


def require_admin(request: Request) -> dict[str, Any]:
    user = require_approved(request)
    if user["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator permission is required.",
        )
    return user
