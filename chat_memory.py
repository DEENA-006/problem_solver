"""Dual-backend persistent chat history, auth, sessions, and learning tracker."""

from __future__ import annotations

import base64
from contextlib import contextmanager
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from PIL import Image

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "chat_memory.db"

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_AVATAR_PALETTE = (
    "#4285F4",
    "#8B5CF6",
    "#0EA5E9",
    "#10B981",
    "#EC4899",
    "#F59E0B",
)
_MAX_THUMB_PX = 640
_GUEST_KEY = "guest"
_SESSION_TTL_SEC = 30 * 24 * 3600
_RESET_TTL_SEC = 15 * 60
_MAX_LOGIN_FAILURES = 5
_LOGIN_WINDOW_SEC = 5 * 60


def get_max_conversations() -> int:
    """Return configurable soft limit for saved conversations (never silently deletes)."""
    try:
        val = int(os.getenv("MAX_CONVERSATIONS", "200"))
        return max(30, val)
    except ValueError:
        return 200


def get_database_url() -> str:
    """Return configured Postgres connection string if present (Supabase / Neon / Render)."""
    raw = (os.getenv("DATABASE_URL") or "").strip()
    if raw.startswith("postgres://"):
        raw = "postgresql://" + raw[len("postgres://") :]
    return raw


def _get_auth_secret() -> bytes:
    secret = os.getenv("AUTH_SECRET") or os.getenv("GEMINI_API_KEY") or "stem-tutor-local-dev-secret"
    return hashlib.sha256(secret.encode("utf-8")).digest()


def user_key_for_email(email: str) -> str:
    clean = (email or "").strip().lower()
    return f"user:{clean}" if clean else _GUEST_KEY


def pick_avatar_color(seed: str) -> str:
    idx = sum(ord(ch) for ch in (seed or "S")) % len(_AVATAR_PALETTE)
    return _AVATAR_PALETTE[idx]


def evaluate_password_strength(password: str) -> tuple[int, str, list[str]]:
    """Evaluate password strength on 0-4 scale with actionable hints."""
    pw = password or ""
    missing: list[str] = []
    score = 0
    if len(pw) >= 8:
        score += 1
    else:
        missing.append("at least 8 characters")
    if any(c.islower() for c in pw) and any(c.isupper() for c in pw):
        score += 1
    else:
        missing.append("upper & lowercase letters")
    if any(c.isdigit() for c in pw):
        score += 1
    else:
        missing.append("a number")
    if any(not c.isalnum() for c in pw) or len(pw) >= 12:
        score += 1
    else:
        missing.append("a symbol or 12+ characters")
    labels = ["Too weak", "Weak", "Fair", "Good", "Strong"]
    return score, labels[score], missing


def hash_password(password: str, salt_hex: str | None = None) -> str:
    salt = bytes.fromhex(salt_hex) if salt_hex else os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 150_000)
    return f"pbkdf2_sha256$150000${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    if not password or not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
        salt = bytes.fromhex(parts[2])
        expected = bytes.fromhex(parts[3])
    except ValueError:
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def hash_token(token: str) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def build_public_user(
    *,
    user_key: str,
    name: str,
    email: str,
    avatar_color: str | None = None,
    provider: str = "account",
) -> dict[str, str]:
    clean_name = " ".join((name or "").split()) or (email.split("@")[0].title() if email else "Explorer")
    first_name = clean_name.split(" ")[0]
    initial = (first_name[:1] or "S").upper()
    return {
        "user_key": user_key,
        "name": clean_name,
        "first_name": first_name,
        "email": (email or "").strip().lower(),
        "initial": initial,
        "avatar_color": avatar_color or pick_avatar_color(email or clean_name),
        "provider": provider or "account",
    }


def strip_sensitive_user(user: dict | None) -> dict[str, str] | None:
    """Return ONLY non-sensitive public hints (safe for localStorage chooser)."""
    if not user or not user.get("email"):
        return None
    return build_public_user(
        user_key=str(user.get("user_key") or user_key_for_email(user["email"])),
        name=str(user.get("name") or "Explorer"),
        email=str(user["email"]),
        avatar_color=user.get("avatar_color"),
        provider=str(user.get("provider") or "account"),
    )


def sign_stateless_session_token(user: dict[str, str], exp_ts: float) -> str:
    """Create an HMAC-signed token carrying non-sensitive user profile for ephemeral fallback."""
    payload = {
        "u": strip_sensitive_user(user),
        "exp": int(exp_ts),
        "jti": secrets.token_hex(8),
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(_get_auth_secret(), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"st1.{b64}.{sig}"


def verify_stateless_session_token(token: str) -> dict[str, str] | None:
    if not token or not token.startswith("st1."):
        return None
    parts = token.split(".")
    if len(parts) != 3:
        return None
    _, b64, sig = parts
    expected = hmac.new(_get_auth_secret(), b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        padded = b64 + "=" * (-len(b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        if float(payload.get("exp") or 0) < time.time():
            return None
        return strip_sensitive_user(payload.get("u"))
    except Exception:
        return None


# ══════════════════════════════════════════════════════════════════════════════
# STORAGE BACKEND INTERFACE (SQLite Local Dev + Postgres Cloud via DATABASE_URL)
# ══════════════════════════════════════════════════════════════════════════════
class StorageBackend(ABC):
    """Persistence interface shared by SQLite (dev) and PostgreSQL (production)."""

    name: str = "base"

    @abstractmethod
    def get_user_by_email(self, email: str) -> dict[str, Any] | None: ...

    @abstractmethod
    def get_user_by_key(self, user_key: str) -> dict[str, Any] | None: ...

    @abstractmethod
    def create_user(
        self,
        *,
        user_key: str,
        email: str,
        name: str,
        pw_hash: str,
        avatar_color: str,
        provider: str,
    ) -> None: ...

    @abstractmethod
    def update_user_profile(
        self,
        user_key: str,
        *,
        name: str | None = None,
        avatar_color: str | None = None,
        pw_hash: str | None = None,
    ) -> None: ...

    @abstractmethod
    def create_session(self, token_hash: str, user_key: str, expires_at: float) -> None: ...

    @abstractmethod
    def get_session(self, token_hash: str) -> tuple[str, float, bool] | None: ...

    @abstractmethod
    def revoke_session(self, token_hash: str) -> None: ...

    @abstractmethod
    def revoke_user_sessions(self, user_key: str) -> None: ...

    @abstractmethod
    def record_login_attempt(self, email: str, succeeded: bool) -> None: ...

    @abstractmethod
    def count_recent_failures(self, email: str, since_ts: float) -> int: ...

    @abstractmethod
    def create_password_reset(self, email: str, code_hash: str, expires_at: float) -> None: ...

    @abstractmethod
    def consume_password_reset(self, email: str, code_hash: str, now_ts: float) -> bool: ...

    @abstractmethod
    def load_workspace(self, user_key: str) -> dict[str, Any] | None: ...

    @abstractmethod
    def save_workspace(self, user_key: str, raw_json: str, updated_at: float) -> None: ...

    @abstractmethod
    def load_progress(self, user_key: str) -> dict[str, Any] | None: ...

    @abstractmethod
    def save_progress(self, user_key: str, raw_json: str, updated_at: float) -> None: ...


class SQLiteBackend(StorageBackend):
    """Local file-backed SQLite persistence (for development or single-host use)."""

    name = "sqlite"

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._init_schema()

    @contextmanager
    def _conn(self):
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_key TEXT PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    pw_hash TEXT NOT NULL,
                    avatar_color TEXT NOT NULL,
                    provider TEXT NOT NULL DEFAULT 'account',
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS workspaces (
                    user_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_key TEXT NOT NULL,
                    expires_at REAL NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS login_attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL,
                    succeeded INTEGER NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS password_resets (
                    email TEXT PRIMARY KEY,
                    code_hash TEXT NOT NULL,
                    expires_at REAL NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS user_progress (
                    user_key TEXT PRIMARY KEY,
                    progress_json TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );
                """
            )
            conn.commit()

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT user_key, email, name, pw_hash, avatar_color, provider FROM users WHERE email = ?",
                (email.strip().lower(),),
            ).fetchone()
        if not row:
            return None
        return {
            "user_key": row[0],
            "email": row[1],
            "name": row[2],
            "pw_hash": row[3],
            "avatar_color": row[4],
            "provider": row[5],
        }

    def get_user_by_key(self, user_key: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT user_key, email, name, pw_hash, avatar_color, provider FROM users WHERE user_key = ?",
                (user_key,),
            ).fetchone()
        if not row:
            return None
        return {
            "user_key": row[0],
            "email": row[1],
            "name": row[2],
            "pw_hash": row[3],
            "avatar_color": row[4],
            "provider": row[5],
        }

    def create_user(
        self,
        *,
        user_key: str,
        email: str,
        name: str,
        pw_hash: str,
        avatar_color: str,
        provider: str,
    ) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO users (user_key, email, name, pw_hash, avatar_color, provider, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_key) DO UPDATE SET
                    name = excluded.name,
                    pw_hash = CASE WHEN excluded.pw_hash != '' THEN excluded.pw_hash ELSE users.pw_hash END,
                    avatar_color = excluded.avatar_color,
                    provider = excluded.provider
                """,
                (user_key, email.strip().lower(), name, pw_hash, avatar_color, provider, time.time()),
            )
            conn.commit()

    def update_user_profile(
        self,
        user_key: str,
        *,
        name: str | None = None,
        avatar_color: str | None = None,
        pw_hash: str | None = None,
    ) -> None:
        sets: list[str] = []
        vals: list[Any] = []
        if name is not None:
            sets.append("name = ?")
            vals.append(name)
        if avatar_color is not None:
            sets.append("avatar_color = ?")
            vals.append(avatar_color)
        if pw_hash is not None:
            sets.append("pw_hash = ?")
            vals.append(pw_hash)
        if not sets:
            return
        vals.append(user_key)
        with self._conn() as conn:
            conn.execute(f"UPDATE users SET {', '.join(sets)} WHERE user_key = ?", tuple(vals))
            conn.commit()

    def create_session(self, token_hash: str, user_key: str, expires_at: float) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO sessions (token_hash, user_key, expires_at, revoked, created_at)
                VALUES (?, ?, ?, 0, ?)
                """,
                (token_hash, user_key, expires_at, time.time()),
            )
            conn.commit()

    def get_session(self, token_hash: str) -> tuple[str, float, bool] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT user_key, expires_at, revoked FROM sessions WHERE token_hash = ?",
                (token_hash,),
            ).fetchone()
        return (row[0], float(row[1]), bool(row[2])) if row else None

    def revoke_session(self, token_hash: str) -> None:
        with self._conn() as conn:
            conn.execute("UPDATE sessions SET revoked = 1 WHERE token_hash = ?", (token_hash,))
            conn.commit()

    def revoke_user_sessions(self, user_key: str) -> None:
        with self._conn() as conn:
            conn.execute("UPDATE sessions SET revoked = 1 WHERE user_key = ?", (user_key,))
            conn.commit()

    def record_login_attempt(self, email: str, succeeded: bool) -> None:
        clean = email.strip().lower()
        with self._conn() as conn:
            if succeeded:
                conn.execute("DELETE FROM login_attempts WHERE email = ?", (clean,))
            else:
                conn.execute(
                    "INSERT INTO login_attempts (email, succeeded, created_at) VALUES (?, ?, ?)",
                    (clean, 0, time.time()),
                )
            conn.commit()

    def count_recent_failures(self, email: str, since_ts: float) -> int:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM login_attempts WHERE email = ? AND succeeded = 0 AND created_at >= ?",
                (email.strip().lower(), since_ts),
            ).fetchone()
        return int(row[0]) if row else 0

    def create_password_reset(self, email: str, code_hash: str, expires_at: float) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO password_resets (email, code_hash, expires_at, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (email.strip().lower(), code_hash, expires_at, time.time()),
            )
            conn.commit()

    def consume_password_reset(self, email: str, code_hash: str, now_ts: float) -> bool:
        clean = email.strip().lower()
        with self._conn() as conn:
            row = conn.execute(
                "SELECT code_hash, expires_at FROM password_resets WHERE email = ?",
                (clean,),
            ).fetchone()
            if not row or float(row[1]) < now_ts:
                return False
            if not hmac.compare_digest(row[0], code_hash):
                return False
            conn.execute("DELETE FROM password_resets WHERE email = ?", (clean,))
            conn.commit()
            return True

    def load_workspace(self, user_key: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT payload_json FROM workspaces WHERE user_key = ?", (user_key,)
            ).fetchone()
        if not row:
            return None
        try:
            data = json.loads(row[0])
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def save_workspace(self, user_key: str, raw_json: str, updated_at: float) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO workspaces (user_key, payload_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(user_key) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                """,
                (user_key, raw_json, updated_at),
            )
            conn.commit()

    def load_progress(self, user_key: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT progress_json FROM user_progress WHERE user_key = ?", (user_key,)
            ).fetchone()
        if not row:
            return None
        try:
            data = json.loads(row[0])
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def save_progress(self, user_key: str, raw_json: str, updated_at: float) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO user_progress (user_key, progress_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(user_key) DO UPDATE SET
                    progress_json = excluded.progress_json,
                    updated_at = excluded.updated_at
                """,
                (user_key, raw_json, updated_at),
            )
            conn.commit()


class PostgresBackend(StorageBackend):
    """Hosted PostgreSQL backend (Supabase / Neon / Render Postgres via DATABASE_URL)."""

    name = "postgres"

    def __init__(self, dsn: str) -> None:
        import psycopg

        self._psycopg = psycopg
        self.dsn = dsn
        self._init_schema()

    @contextmanager
    def _conn(self):
        conn = self._psycopg.connect(self.dsn, connect_timeout=10)
        try:
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        stmts = [
            """
            CREATE TABLE IF NOT EXISTS users (
                user_key TEXT PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                pw_hash TEXT NOT NULL,
                avatar_color TEXT NOT NULL,
                provider TEXT NOT NULL DEFAULT 'account',
                created_at DOUBLE PRECISION NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS workspaces (
                user_key TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL,
                updated_at DOUBLE PRECISION NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_key TEXT NOT NULL,
                expires_at DOUBLE PRECISION NOT NULL,
                revoked BOOLEAN NOT NULL DEFAULT FALSE,
                created_at DOUBLE PRECISION NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS login_attempts (
                id SERIAL PRIMARY KEY,
                email TEXT NOT NULL,
                succeeded BOOLEAN NOT NULL,
                created_at DOUBLE PRECISION NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS password_resets (
                email TEXT PRIMARY KEY,
                code_hash TEXT NOT NULL,
                expires_at DOUBLE PRECISION NOT NULL,
                created_at DOUBLE PRECISION NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS user_progress (
                user_key TEXT PRIMARY KEY,
                progress_json TEXT NOT NULL,
                updated_at DOUBLE PRECISION NOT NULL
            )
            """,
        ]
        with self._conn() as conn:
            with conn.cursor() as cur:
                for sql in stmts:
                    cur.execute(sql)
            conn.commit()

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT user_key, email, name, pw_hash, avatar_color, provider FROM users WHERE email = %s",
                    (email.strip().lower(),),
                )
                row = cur.fetchone()
        if not row:
            return None
        return {
            "user_key": row[0],
            "email": row[1],
            "name": row[2],
            "pw_hash": row[3],
            "avatar_color": row[4],
            "provider": row[5],
        }

    def get_user_by_key(self, user_key: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT user_key, email, name, pw_hash, avatar_color, provider FROM users WHERE user_key = %s",
                    (user_key,),
                )
                row = cur.fetchone()
        if not row:
            return None
        return {
            "user_key": row[0],
            "email": row[1],
            "name": row[2],
            "pw_hash": row[3],
            "avatar_color": row[4],
            "provider": row[5],
        }

    def create_user(
        self,
        *,
        user_key: str,
        email: str,
        name: str,
        pw_hash: str,
        avatar_color: str,
        provider: str,
    ) -> None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO users (user_key, email, name, pw_hash, avatar_color, provider, created_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT(user_key) DO UPDATE SET
                        name = EXCLUDED.name,
                        pw_hash = CASE WHEN EXCLUDED.pw_hash != '' THEN EXCLUDED.pw_hash ELSE users.pw_hash END,
                        avatar_color = EXCLUDED.avatar_color,
                        provider = EXCLUDED.provider
                    """,
                    (user_key, email.strip().lower(), name, pw_hash, avatar_color, provider, time.time()),
                )
            conn.commit()

    def update_user_profile(
        self,
        user_key: str,
        *,
        name: str | None = None,
        avatar_color: str | None = None,
        pw_hash: str | None = None,
    ) -> None:
        sets: list[str] = []
        vals: list[Any] = []
        if name is not None:
            sets.append("name = %s")
            vals.append(name)
        if avatar_color is not None:
            sets.append("avatar_color = %s")
            vals.append(avatar_color)
        if pw_hash is not None:
            sets.append("pw_hash = %s")
            vals.append(pw_hash)
        if not sets:
            return
        vals.append(user_key)
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(f"UPDATE users SET {', '.join(sets)} WHERE user_key = %s", tuple(vals))
            conn.commit()

    def create_session(self, token_hash: str, user_key: str, expires_at: float) -> None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO sessions (token_hash, user_key, expires_at, revoked, created_at)
                    VALUES (%s, %s, %s, FALSE, %s)
                    ON CONFLICT(token_hash) DO UPDATE SET
                        user_key = EXCLUDED.user_key,
                        expires_at = EXCLUDED.expires_at,
                        revoked = FALSE
                    """,
                    (token_hash, user_key, expires_at, time.time()),
                )
            conn.commit()

    def get_session(self, token_hash: str) -> tuple[str, float, bool] | None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT user_key, expires_at, revoked FROM sessions WHERE token_hash = %s",
                    (token_hash,),
                )
                row = cur.fetchone()
        return (row[0], float(row[1]), bool(row[2])) if row else None

    def revoke_session(self, token_hash: str) -> None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE sessions SET revoked = TRUE WHERE token_hash = %s", (token_hash,))
            conn.commit()

    def revoke_user_sessions(self, user_key: str) -> None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE sessions SET revoked = TRUE WHERE user_key = %s", (user_key,))
            conn.commit()

    def record_login_attempt(self, email: str, succeeded: bool) -> None:
        clean = email.strip().lower()
        with self._conn() as conn:
            with conn.cursor() as cur:
                if succeeded:
                    cur.execute("DELETE FROM login_attempts WHERE email = %s", (clean,))
                else:
                    cur.execute(
                        "INSERT INTO login_attempts (email, succeeded, created_at) VALUES (%s, %s, %s)",
                        (clean, False, time.time()),
                    )
            conn.commit()

    def count_recent_failures(self, email: str, since_ts: float) -> int:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM login_attempts WHERE email = %s AND succeeded = FALSE AND created_at >= %s",
                    (email.strip().lower(), since_ts),
                )
                row = cur.fetchone()
        return int(row[0]) if row else 0

    def create_password_reset(self, email: str, code_hash: str, expires_at: float) -> None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO password_resets (email, code_hash, expires_at, created_at)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT(email) DO UPDATE SET
                        code_hash = EXCLUDED.code_hash,
                        expires_at = EXCLUDED.expires_at,
                        created_at = EXCLUDED.created_at
                    """,
                    (email.strip().lower(), code_hash, expires_at, time.time()),
                )
            conn.commit()

    def consume_password_reset(self, email: str, code_hash: str, now_ts: float) -> bool:
        clean = email.strip().lower()
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT code_hash, expires_at FROM password_resets WHERE email = %s",
                    (clean,),
                )
                row = cur.fetchone()
                if not row or float(row[1]) < now_ts or not hmac.compare_digest(row[0], code_hash):
                    return False
                cur.execute("DELETE FROM password_resets WHERE email = %s", (clean,))
            conn.commit()
            return True

    def load_workspace(self, user_key: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT payload_json FROM workspaces WHERE user_key = %s", (user_key,)
                )
                row = cur.fetchone()
        if not row:
            return None
        try:
            data = json.loads(row[0])
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def save_workspace(self, user_key: str, raw_json: str, updated_at: float) -> None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO workspaces (user_key, payload_json, updated_at)
                    VALUES (%s, %s, %s)
                    ON CONFLICT(user_key) DO UPDATE SET
                        payload_json = EXCLUDED.payload_json,
                        updated_at = EXCLUDED.updated_at
                    """,
                    (user_key, raw_json, updated_at),
                )
            conn.commit()

    def load_progress(self, user_key: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT progress_json FROM user_progress WHERE user_key = %s", (user_key,)
                )
                row = cur.fetchone()
        if not row:
            return None
        try:
            data = json.loads(row[0])
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def save_progress(self, user_key: str, raw_json: str, updated_at: float) -> None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO user_progress (user_key, progress_json, updated_at)
                    VALUES (%s, %s, %s)
                    ON CONFLICT(user_key) DO UPDATE SET
                        progress_json = EXCLUDED.progress_json,
                        updated_at = EXCLUDED.updated_at
                    """,
                    (user_key, raw_json, updated_at),
                )
            conn.commit()


_BACKEND_CACHE: dict[tuple[str, str], StorageBackend] = {}


def reset_backend_cache() -> None:
    _BACKEND_CACHE.clear()


def get_backend() -> StorageBackend:
    """Return active storage backend (Postgres when DATABASE_URL is set, else local SQLite)."""
    dsn = get_database_url()
    cache_key = ("postgres", dsn) if dsn else ("sqlite", str(DB_PATH))
    cached = _BACKEND_CACHE.get(cache_key)
    if cached is not None:
        return cached

    if dsn:
        try:
            backend: StorageBackend = PostgresBackend(dsn)
            _BACKEND_CACHE[cache_key] = backend
            return backend
        except Exception:
            # Fall back to SQLite safely if cloud DB URL is unreachable locally
            pass

    fallback = SQLiteBackend(DB_PATH)
    _BACKEND_CACHE[("sqlite", str(DB_PATH))] = fallback
    return fallback


def is_cloud_sync_enabled() -> bool:
    return bool(get_database_url()) and get_backend().name == "postgres"


# ══════════════════════════════════════════════════════════════════════════════
# AUTHENTICATION, SESSIONS & PASSWORD RECOVERY
# ══════════════════════════════════════════════════════════════════════════════
def issue_session_for_user(user: dict[str, str]) -> str:
    """Create and persist a signed session token for an authenticated user."""
    exp = time.time() + _SESSION_TTL_SEC
    token = sign_stateless_session_token(user, exp)
    get_backend().create_session(hash_token(token), user["user_key"], exp)
    return token


def verify_session_token(token: str | None) -> dict[str, str] | None:
    """Verify an active session token against backend DB (respecting revocation)."""
    if not token:
        return None
    backend = get_backend()
    rec = backend.get_session(hash_token(token))
    if rec is not None:
        user_key, exp, is_revoked = rec
        if is_revoked or exp < time.time():
            backend.revoke_session(hash_token(token))
            return None
        row = backend.get_user_by_key(user_key)
        if row:
            return strip_sensitive_user(row)
        return None

    # Only if SQLite was wiped clean (ephemeral container reset & user row absent),
    # allow valid cryptographic HMAC token verification once without bypassing revocation.
    if backend.name == "sqlite":
        parsed = verify_stateless_session_token(token)
        if parsed and not backend.get_user_by_key(parsed["user_key"]):
            return parsed
    return None


def revoke_session_token(token: str | None) -> None:
    if token:
        get_backend().revoke_session(hash_token(token))


def register_user(
    name: str,
    email: str,
    password: str,
    *,
    min_pw_length: int = 8,
) -> tuple[bool, str, dict[str, str] | None, str | None]:
    clean_name = " ".join((name or "").split())
    clean_email = (email or "").strip().lower()
    if len(clean_name) < 2:
        return False, "Please enter your name (at least 2 characters).", None, None
    if not _EMAIL_RE.match(clean_email):
        return False, "Please enter a valid email address.", None, None
    if len(password or "") < min_pw_length:
        return False, f"Please choose a password of at least {min_pw_length} characters.", None, None

    backend = get_backend()
    if backend.get_user_by_email(clean_email):
        return False, "An account with this email already exists. Please sign in instead.", None, None

    ukey = user_key_for_email(clean_email)
    pw_hash = hash_password(password)
    color = pick_avatar_color(clean_email)
    backend.create_user(
        user_key=ukey,
        email=clean_email,
        name=clean_name,
        pw_hash=pw_hash,
        avatar_color=color,
        provider="account",
    )
    user_obj = build_public_user(
        user_key=ukey,
        name=clean_name,
        email=clean_email,
        avatar_color=color,
        provider="account",
    )
    token = issue_session_for_user(user_obj)
    return True, "Account created and signed in.", user_obj, token


def authenticate_user(
    email: str,
    password: str,
) -> tuple[bool, str, dict[str, str] | None, str | None]:
    clean_email = (email or "").strip().lower()
    if not _EMAIL_RE.match(clean_email):
        return False, "Please enter a valid email address.", None, None
    if not password:
        return False, "Please enter your password.", None, None

    backend = get_backend()
    recent_failures = backend.count_recent_failures(clean_email, time.time() - _LOGIN_WINDOW_SEC)
    if recent_failures >= _MAX_LOGIN_FAILURES:
        return (
            False,
            "Too many failed sign-in attempts. Please wait 5 minutes or reset your password.",
            None,
            None,
        )

    row = backend.get_user_by_email(clean_email)
    if not row:
        backend.record_login_attempt(clean_email, False)
        return False, "No account found for that email. Switch to Create account to register.", None, None

    if not verify_password(password, row.get("pw_hash", "")):
        backend.record_login_attempt(clean_email, False)
        remaining = max(0, _MAX_LOGIN_FAILURES - (recent_failures + 1))
        suffix = f" ({remaining} attempts remaining)" if remaining > 0 else " (account temporarily locked for 5 min)"
        return False, f"Incorrect password for this account.{suffix}", None, None

    backend.record_login_attempt(clean_email, True)
    user_obj = strip_sensitive_user(row)
    assert user_obj is not None
    token = issue_session_for_user(user_obj)
    return True, "Signed in.", user_obj, token


def upsert_oauth_user(email: str, name: str, provider: str = "google") -> tuple[dict[str, str], str]:
    """Create or update an OAuth-verified user account (no password stored)."""
    clean_email = email.strip().lower()
    backend = get_backend()
    existing = backend.get_user_by_email(clean_email)
    ukey = existing["user_key"] if existing else user_key_for_email(clean_email)
    color = existing["avatar_color"] if existing else pick_avatar_color(clean_email)
    backend.create_user(
        user_key=ukey,
        email=clean_email,
        name=name or clean_email.split("@")[0].title(),
        pw_hash=existing["pw_hash"] if existing else "",
        avatar_color=color,
        provider=provider,
    )
    user_obj = build_public_user(
        user_key=ukey,
        name=name or clean_email.split("@")[0].title(),
        email=clean_email,
        avatar_color=color,
        provider=provider,
    )
    token = issue_session_for_user(user_obj)
    return user_obj, token


def update_profile(user_key: str, *, name: str, avatar_color: str) -> tuple[bool, str, dict[str, str] | None]:
    clean_name = " ".join((name or "").split())
    if len(clean_name) < 2:
        return False, "Name must be at least 2 characters.", None
    backend = get_backend()
    backend.update_user_profile(user_key, name=clean_name, avatar_color=avatar_color)
    updated = backend.get_user_by_key(user_key)
    return True, "Profile updated.", strip_sensitive_user(updated)


def change_password(user_key: str, current_pw: str, new_pw: str, *, min_pw_length: int = 8) -> tuple[bool, str]:
    backend = get_backend()
    row = backend.get_user_by_key(user_key)
    if not row:
        return False, "Account not found."
    if row.get("pw_hash") and not verify_password(current_pw, row["pw_hash"]):
        return False, "Current password is incorrect."
    if len(new_pw or "") < min_pw_length:
        return False, f"New password must be at least {min_pw_length} characters."
    backend.update_user_profile(user_key, pw_hash=hash_password(new_pw))
    backend.revoke_user_sessions(user_key)
    return True, "Password updated. Other active sessions were signed out."


def request_password_reset_code(email: str) -> tuple[bool, str, str | None]:
    """Generate a time-limited recovery code (15 min expiry) for an existing account."""
    clean_email = (email or "").strip().lower()
    if not _EMAIL_RE.match(clean_email):
        return False, "Please enter a valid email address.", None
    backend = get_backend()
    if not backend.get_user_by_email(clean_email):
        return False, "No account found with that email.", None
    code = f"{secrets.randbelow(900_000) + 100_000}"
    backend.create_password_reset(clean_email, hash_token(code), time.time() + _RESET_TTL_SEC)
    return True, "Recovery code generated (expires in 15 minutes).", code


def reset_password_with_code(email: str, code: str, new_pw: str, *, min_pw_length: int = 8) -> tuple[bool, str]:
    clean_email = (email or "").strip().lower()
    if not code or len(new_pw or "") < min_pw_length:
        return False, f"Enter your recovery code and a password of at least {min_pw_length} characters."
    backend = get_backend()
    row = backend.get_user_by_email(clean_email)
    if not row:
        return False, "Account not found."
    if not backend.consume_password_reset(clean_email, hash_token(code.strip()), time.time()):
        return False, "Invalid or expired recovery code."
    backend.update_user_profile(row["user_key"], pw_hash=hash_password(new_pw))
    backend.record_login_attempt(clean_email, True)
    backend.revoke_user_sessions(row["user_key"])
    return True, "Password has been reset. You can now sign in with your new password."


# ══════════════════════════════════════════════════════════════════════════════
# CONVERSATION, IMAGE & PROGRESS SERIALIZATION
# ══════════════════════════════════════════════════════════════════════════════
def _compress_image_to_b64(raw_bytes: bytes) -> str:
    if not raw_bytes:
        return ""
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            rgb = img.convert("RGB")
            rgb.thumbnail((_MAX_THUMB_PX, _MAX_THUMB_PX), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=72, optimize=True)
            encoded_bytes = buf.getvalue()
    except Exception:
        encoded_bytes = raw_bytes if len(raw_bytes) <= 120_000 else b""
    return base64.b64encode(encoded_bytes).decode("ascii") if encoded_bytes else ""


def infer_subject_tag(title: str, messages: list[dict[str, Any]], fallback: str = "all") -> str:
    """Auto-tag conversation subject for sidebar folder filtering."""
    blob = " " + (title + " " + " ".join(str(m.get("content") or "")[:160] for m in messages[:2])).lower() + " "
    if any(k in blob for k in ("integral", "derivative", "matrix", "eigen", "algebra", "equation", "taylor", "calculus", "polynomial", "theorem", "math", "geometry", "trigonometry")):
        return "math"
    if any(k in blob for k in ("physics", "velocity", "force", "projectile", "momentum", "quantum", "relativity", "carnot", "thermodynamics", "optics", "electric", "magnetic", "schrödinger", "wave", "newton")):
        return "physics"
    if any(k in blob for k in ("python", "algorithm", "code", "binary search", "dijkstra", "cache", "complexity", "array", "java", "c++", "function", "loop", "binary tree", "recursion", "computer science", "data structure")):
        return "cs"
    if any(k in blob for k in ("molecule", "redox", "acid", "buffer", "molarity", "ph ", " ph", "titration", "reaction", "gibbs", "chemistry", "stoichiom")):
        return "chemistry"
    if any(k in blob for k in ("dna", "rna", "crispr", "enzyme", "cell", "gene", "protein", "biology", "mitosis", "photosynthesis")):
        return "biology"
    if fallback in ("math", "physics", "cs", "chemistry", "biology", "chem_bio"):
        return fallback
    return "general"


def _sanitize_relevant_images(rel_imgs: Any) -> list[dict[str, str]]:
    if not isinstance(rel_imgs, list) or not rel_imgs:
        return []
    clean_rel: list[dict[str, str]] = []
    for rim in rel_imgs[:4]:
        if isinstance(rim, dict) and (rim.get("url") or rim.get("thumb_url")):
            item_dict = {
                "url": str(rim.get("url") or ""),
                "thumb_url": str(rim.get("thumb_url") or rim.get("url") or ""),
                "title": str(rim.get("title") or ""),
                "caption": str(rim.get("caption") or ""),
                "source_name": str(rim.get("source_name") or ""),
                "source_url": str(rim.get("source_url") or ""),
                "license": str(rim.get("license") or ""),
                "author": str(rim.get("author") or ""),
            }
            if isinstance(rim.get("thumb_b64"), str) and rim.get("thumb_b64"):
                item_dict["thumb_b64"] = rim["thumb_b64"]
            clean_rel.append(item_dict)
    return clean_rel


def serialize_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages or []:
        entry: dict[str, Any] = {
            "role": m.get("role", "user"),
            "content": str(m.get("content", "")),
        }
        imgs_out: list[dict[str, str]] = []
        for item in m.get("images") or []:
            raw = item.get("bytes")
            b64 = _compress_image_to_b64(bytes(raw)) if raw else (item.get("b64") or "")
            if b64:
                imgs_out.append(
                    {
                        "b64": b64,
                        "mime_type": item.get("mime_type") or "image/jpeg",
                        "name": str(item.get("name") or "image"),
                    }
                )
        if imgs_out:
            entry["images"] = imgs_out
            entry["image_b64"] = imgs_out[0]["b64"]
        elif m.get("image_bytes"):
            b64 = _compress_image_to_b64(bytes(m["image_bytes"]))
            if b64:
                entry["image_b64"] = b64
        elif m.get("image_b64"):
            entry["image_b64"] = m["image_b64"]

        for opt_key in (
            "file_context",
            "file_names",
            "failed",
            "stopped",
            "error_msg",
            "model_used",
            "fallback_from",
            "is_fallback",
            "plot_spec",
            "quiz_data",
            "flashcards",
        ):
            if m.get(opt_key) is not None:
                entry[opt_key] = m[opt_key]
        clean_rel = _sanitize_relevant_images(m.get("relevant_images"))
        if clean_rel:
            entry["relevant_images"] = clean_rel
        out.append(entry)
    return out


def deserialize_messages(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in items or []:
        entry: dict[str, Any] = {
            "role": m.get("role", "user"),
            "content": str(m.get("content", "")),
        }
        imgs_in = m.get("images") or []
        imgs_out: list[dict[str, Any]] = []
        for item in imgs_in:
            b64 = item.get("b64")
            if isinstance(b64, str) and b64:
                try:
                    imgs_out.append(
                        {
                            "bytes": base64.b64decode(b64),
                            "mime_type": item.get("mime_type") or "image/jpeg",
                            "name": item.get("name") or "image",
                        }
                    )
                except Exception:
                    pass
        if imgs_out:
            entry["images"] = imgs_out
            entry["image_bytes"] = imgs_out[0]["bytes"]
        else:
            b64 = m.get("image_b64")
            if isinstance(b64, str) and b64:
                try:
                    decoded = base64.b64decode(b64)
                    entry["image_bytes"] = decoded
                    entry["images"] = [{"bytes": decoded, "mime_type": "image/jpeg", "name": "image"}]
                except Exception:
                    pass

        for opt_key in (
            "file_context",
            "file_names",
            "failed",
            "stopped",
            "error_msg",
            "model_used",
            "fallback_from",
            "is_fallback",
            "plot_spec",
            "quiz_data",
            "flashcards",
        ):
            if m.get(opt_key) is not None:
                entry[opt_key] = m[opt_key]
        clean_rel = _sanitize_relevant_images(m.get("relevant_images"))
        if clean_rel:
            entry["relevant_images"] = clean_rel
        out.append(entry)
    return out


def serialize_conversations(convs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for c in convs or []:
        if not c or not c.get("id"):
            continue
        msgs = serialize_messages(c.get("messages") or [])
        out.append(
            {
                "id": str(c["id"]),
                "title": str(c.get("title") or "New STEM chat"),
                "custom_title": bool(c.get("custom_title", False)),
                "subject": str(c.get("subject") or infer_subject_tag(str(c.get("title") or ""), c.get("messages") or [])),
                "pinned": bool(c.get("pinned", False)),
                "updated": float(c.get("updated") or 0.0),
                "messages": msgs,
            }
        )
    return out


def deserialize_conversations(convs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for c in convs or []:
        if not c or not c.get("id"):
            continue
        msgs = deserialize_messages(c.get("messages") or [])
        out.append(
            {
                "id": str(c["id"]),
                "title": str(c.get("title") or "New STEM chat"),
                "custom_title": bool(c.get("custom_title", False)),
                "subject": str(c.get("subject") or infer_subject_tag(str(c.get("title") or ""), msgs)),
                "pinned": bool(c.get("pinned", False)),
                "updated": float(c.get("updated") or 0.0),
                "messages": msgs,
            }
        )
    return out


def load_workspace(user_key: str) -> dict[str, Any] | None:
    return get_backend().load_workspace(user_key or _GUEST_KEY)


def save_workspace(user_key: str, payload: dict[str, Any]) -> dict[str, Any]:
    ukey = user_key or _GUEST_KEY
    selected_mdl = payload.get("selectedModel") or payload.get("activeModel") or "gemini-3.5-flash"
    normalized = {
        "conversations": serialize_conversations(payload.get("conversations") or []),
        "currentConvId": payload.get("currentConvId"),
        "tutorLevel": payload.get("tutorLevel") or "Undergraduate",
        "tutorStyle": payload.get("tutorStyle") or "Step-by-step",
        "subjectFocus": payload.get("subjectFocus") or "all",
        "selectedModel": selected_mdl,
        "lastUsedModel": payload.get("lastUsedModel") or selected_mdl,
        "hideImages": bool(payload.get("hideImages", False)),
        "updatedAt": float(payload.get("updatedAt") or time.time()),
        "clearedAt": float(payload.get("clearedAt") or 0.0),
    }
    raw_json = json.dumps(normalized, ensure_ascii=False)
    get_backend().save_workspace(ukey, raw_json, normalized["updatedAt"])
    return normalized


def merge_conversation_lists(primary: list[dict[str, Any]], secondary: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {}
    for c in secondary or []:
        cid = str(c.get("id") or "")
        if cid:
            by_id[cid] = dict(c)
    for c in primary or []:
        cid = str(c.get("id") or "")
        if not cid:
            continue
        prev = by_id.get(cid)
        if not prev:
            by_id[cid] = dict(c)
        else:
            c_upd = float(c.get("updated") or 0.0)
            p_upd = float(prev.get("updated") or 0.0)
            c_len = len(c.get("messages") or [])
            p_len = len(prev.get("messages") or [])
            if (c_upd, c_len) >= (p_upd, p_len):
                merged = dict(c)
                merged["pinned"] = bool(c.get("pinned") or prev.get("pinned"))
                by_id[cid] = merged
    return sorted(
        by_id.values(),
        key=lambda item: float(item.get("updated") or 0.0),
        reverse=True,
    )


def merge_workspaces(server_ws: dict[str, Any] | None, client_ws: dict[str, Any] | None) -> dict[str, Any]:
    s = server_ws if isinstance(server_ws, dict) else {}
    c = client_ws if isinstance(client_ws, dict) else {}
    s_ts = float(s.get("updatedAt") or 0.0)
    c_ts = float(c.get("updatedAt") or 0.0)
    cleared_at = max(float(s.get("clearedAt") or 0.0), float(c.get("clearedAt") or 0.0))

    newer, older = (c, s) if c_ts >= s_ts else (s, c)
    newer_convs = [cv for cv in (newer.get("conversations") or []) if float(cv.get("updated") or 0.0) >= cleared_at]
    older_convs = [cv for cv in (older.get("conversations") or []) if float(cv.get("updated") or 0.0) >= cleared_at]

    merged_convs = merge_conversation_lists(newer_convs, older_convs)
    valid_ids = {item["id"] for item in merged_convs}
    if "currentConvId" in newer:
        cur_id = newer.get("currentConvId")
        if cur_id not in valid_ids:
            cur_id = None
    elif "currentConvId" in older and older.get("currentConvId") in valid_ids:
        cur_id = older.get("currentConvId")
    else:
        cur_id = None

    selected_mdl = (
        newer.get("selectedModel")
        or newer.get("activeModel")
        or older.get("selectedModel")
        or older.get("activeModel")
        or "gemini-3.5-flash"
    )
    last_used = newer.get("lastUsedModel") or older.get("lastUsedModel") or selected_mdl

    return {
        "conversations": merged_convs,
        "currentConvId": cur_id,
        "tutorLevel": newer.get("tutorLevel") or older.get("tutorLevel") or "Undergraduate",
        "tutorStyle": newer.get("tutorStyle") or older.get("tutorStyle") or "Step-by-step",
        "subjectFocus": newer.get("subjectFocus") or older.get("subjectFocus") or "all",
        "selectedModel": selected_mdl,
        "lastUsedModel": last_used,
        "hideImages": bool(newer["hideImages"] if "hideImages" in newer else older.get("hideImages", False)),
        "updatedAt": max(s_ts, c_ts, time.time()),
        "clearedAt": cleared_at,
    }


def load_progress_data(user_key: str) -> dict[str, Any] | None:
    return get_backend().load_progress(user_key or _GUEST_KEY)


def save_progress_data(user_key: str, progress_dict: dict[str, Any]) -> None:
    raw = json.dumps(progress_dict, ensure_ascii=False)
    get_backend().save_progress(user_key or _GUEST_KEY, raw, time.time())
