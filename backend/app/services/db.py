import hashlib
import hmac
import secrets
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from app.core.config import BACKEND_DIR

DB_DIR = BACKEND_DIR / "data"
DB_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DB_DIR / "abhyas.db"

_db_lock = threading.Lock()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    with _db_lock:
        conn = _connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    username TEXT UNIQUE NOT NULL COLLATE NOCASE,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS auth_tokens (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS session_owners (
                    session_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                """
            )
            conn.commit()
        finally:
            conn.close()


init_db()


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=16384,
        r=8,
        p=1,
    )
    return f"scrypt${salt.hex()}${dk.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, hash_hex = stored.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=16384,
            r=8,
            p=1,
        )
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_user(username: str, password: str) -> Dict[str, Any]:
    clean_username = username.strip()
    if len(clean_username) < 2 or len(clean_username) > 32:
        raise ValueError("Username must be between 2 and 32 characters")
    if len(password) < 4:
        raise ValueError("Password must be at least 4 characters")

    user_id = uuid.uuid4().hex
    now = _now_iso()
    password_hash = _hash_password(password)

    with _db_lock:
        conn = _connect()
        try:
            conn.execute(
                "INSERT INTO users (id, username, password_hash, created_at) VALUES (?, ?, ?, ?)",
                (user_id, clean_username, password_hash, now),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            raise ValueError("Username is already taken")
        finally:
            conn.close()

    return {"id": user_id, "username": clean_username, "created_at": now}


def authenticate_user(username: str, password: str) -> Optional[Dict[str, Any]]:
    clean_username = username.strip()
    if not clean_username or not password:
        return None
    with _db_lock:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT id, username, password_hash, created_at FROM users WHERE username = ?",
                (clean_username,),
            ).fetchone()
        finally:
            conn.close()

    if not row or not _verify_password(password, row["password_hash"]):
        return None
    return {
        "id": row["id"],
        "username": row["username"],
        "created_at": row["created_at"],
    }


def issue_token(user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    token_hash = _hash_token(token)
    now = _now_iso()
    with _db_lock:
        conn = _connect()
        try:
            conn.execute(
                "INSERT INTO auth_tokens (token_hash, user_id, created_at) VALUES (?, ?, ?)",
                (token_hash, user_id, now),
            )
            conn.commit()
        finally:
            conn.close()
    return token


def revoke_token(token: str) -> None:
    token_hash = _hash_token(token)
    with _db_lock:
        conn = _connect()
        try:
            conn.execute("DELETE FROM auth_tokens WHERE token_hash = ?", (token_hash,))
            conn.commit()
        finally:
            conn.close()


def get_user_by_token(token: str) -> Optional[Dict[str, Any]]:
    if not token:
        return None
    token_hash = _hash_token(token)
    with _db_lock:
        conn = _connect()
        try:
            row = conn.execute(
                """
                SELECT u.id, u.username, u.created_at
                FROM auth_tokens t
                JOIN users u ON u.id = t.user_id
                WHERE t.token_hash = ?
                """,
                (token_hash,),
            ).fetchone()
        finally:
            conn.close()
    if not row:
        return None
    return {
        "id": row["id"],
        "username": row["username"],
        "created_at": row["created_at"],
    }


def set_session_owner(session_id: str, user_id: str) -> None:
    now = _now_iso()
    with _db_lock:
        conn = _connect()
        try:
            conn.execute(
                "INSERT OR REPLACE INTO session_owners (session_id, user_id, created_at) VALUES (?, ?, ?)",
                (session_id, user_id, now),
            )
            conn.commit()
        finally:
            conn.close()


def get_session_owner(session_id: str) -> Optional[str]:
    with _db_lock:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT user_id FROM session_owners WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        finally:
            conn.close()
    return row["user_id"] if row else None


def delete_session_owner(session_id: str) -> None:
    with _db_lock:
        conn = _connect()
        try:
            conn.execute(
                "DELETE FROM session_owners WHERE session_id = ?",
                (session_id,),
            )
            conn.commit()
        finally:
            conn.close()
