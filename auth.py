"""Authentication, PBKDF2-HMAC-SHA256 password hashing, and session management."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

SESSION_COOKIE_NAME = "stockpulse_session"
SESSION_TTL_DAYS = 7
PBKDF2_ITERATIONS = 200_000
VALID_ROLES = {"OWNER", "MANAGER", "STAFF"}


def hash_password(password: str) -> str:
    """Hash a plaintext password using PBKDF2-HMAC-SHA256 with a 16-byte random salt."""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2 hash in constant time."""
    try:
        scheme, iter_str, salt_hex, hash_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
    except (ValueError, TypeError):
        return False

    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(candidate, expected)


def hash_token(raw_token: str) -> str:
    """Compute SHA-256 hex digest for an opaque session token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def row_to_user(row: sqlite3.Row | None) -> dict[str, Any] | None:
    """Convert a SQLite user row to a safe public user dictionary."""
    if row is None:
        return None
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "role": row["role"],
        "business_name": row["business_name"],
        "created_at": row["created_at"],
    }


def authenticate_user(conn: sqlite3.Connection, email: str, password: str) -> dict[str, Any] | None:
    """Validate email and password and return user dict if valid."""
    normalized_email = email.strip().lower()
    row = conn.execute("SELECT * FROM users WHERE lower(email) = ?", (normalized_email,)).fetchone()
    if row is None:
        return None
    if not verify_password(password, row["password_hash"]):
        return None
    return row_to_user(row)


def register_user(
    conn: sqlite3.Connection,
    name: str,
    email: str,
    password: str,
    role: str = "STAFF",
    business_name: str = "Harbor Goods India Pvt. Ltd.",
) -> dict[str, Any]:
    """Create a new user account and return its public dictionary."""
    normalized_email = email.strip().lower()
    normalized_role = role.strip().upper()
    if normalized_role not in VALID_ROLES:
        raise ValueError(f"Invalid role '{role}'. Must be one of {sorted(VALID_ROLES)}.")
    if len(password) < 6:
        raise ValueError("Password must be at least 6 characters long.")
    if not name.strip():
        raise ValueError("Name is required.")
    if "@" not in normalized_email:
        raise ValueError("Valid email address is required.")

    existing = conn.execute("SELECT id FROM users WHERE lower(email) = ?", (normalized_email,)).fetchone()
    if existing is not None:
        raise ValueError("An account with this email already exists.")

    now_iso = _utc_now().replace(microsecond=0).isoformat()
    cur = conn.execute(
        """
        INSERT INTO users (name, email, password_hash, role, business_name, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            name.strip(),
            normalized_email,
            hash_password(password),
            normalized_role,
            business_name.strip() or "Harbor Goods India Pvt. Ltd.",
            now_iso,
        ),
    )
    row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
    return row_to_user(row)  # type: ignore[return-value]


def create_session(conn: sqlite3.Connection, user_id: int) -> tuple[str, str]:
    """Create a persistent server-side session and return (raw_token, expires_at_iso)."""
    raw_token = secrets.token_urlsafe(32)
    token_digest = hash_token(raw_token)
    now = _utc_now()
    expires = now + timedelta(days=SESSION_TTL_DAYS)
    now_iso = now.replace(microsecond=0).isoformat()
    expires_iso = expires.replace(microsecond=0).isoformat()

    conn.execute(
        """
        INSERT INTO sessions (user_id, token_hash, created_at, expires_at)
        VALUES (?, ?, ?, ?)
        """,
        (user_id, token_digest, now_iso, expires_iso),
    )
    return raw_token, expires_iso


def get_user_by_token(conn: sqlite3.Connection, raw_token: str | None) -> dict[str, Any] | None:
    """Resolve a raw session token to an active, non-expired user."""
    if not raw_token:
        return None
    token_digest = hash_token(raw_token)
    row = conn.execute(
        """
        SELECT u.*, s.expires_at
        FROM sessions s
        JOIN users u ON u.id = s.user_id
        WHERE s.token_hash = ?
        """,
        (token_digest,),
    ).fetchone()
    if row is None:
        return None

    try:
        expires_dt = datetime.fromisoformat(row["expires_at"])
        if expires_dt.tzinfo is None:
            expires_dt = expires_dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None

    if expires_dt <= _utc_now():
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_digest,))
        return None

    return row_to_user(row)


def revoke_session(conn: sqlite3.Connection, raw_token: str | None) -> None:
    """Delete a session token from the database."""
    if not raw_token:
        return
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_token(raw_token),))
