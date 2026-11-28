"""Persistent chat history and account memory store (SQLite + browser sync helpers)."""

from __future__ import annotations

import base64
from contextlib import contextmanager
import hashlib
import hmac
import io
import json
import os
import re
import sqlite3
import time
from pathlib import Path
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
_MAX_PERSISTED_CONVS = 30
_MAX_THUMB_PX = 640
_GUEST_KEY = "guest"


@contextmanager
def _ensure_db():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=10.0)
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_key TEXT PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                pw_hash TEXT NOT NULL,
                avatar_color TEXT NOT NULL,
                provider TEXT NOT NULL DEFAULT 'account',
                created_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS workspaces (
                user_key TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL,
                updated_at REAL NOT NULL
            )
            """
        )
        conn.commit()
        yield conn
    finally:
        conn.close()


def user_key_for_email(email: str) -> str:
    clean = (email or "").strip().lower()
    return f"user:{clean}" if clean else _GUEST_KEY


def pick_avatar_color(seed: str) -> str:
    idx = sum(ord(ch) for ch in (seed or "S")) % len(_AVATAR_PALETTE)
    return _AVATAR_PALETTE[idx]


def hash_password(password: str, salt_hex: str | None = None) -> str:
    salt = bytes.fromhex(salt_hex) if salt_hex else os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return f"pbkdf2_sha256$120000${salt.hex()}${digest.hex()}"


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


def build_public_user(
    *,
    user_key: str,
    name: str,
    email: str,
    avatar_color: str | None = None,
    provider: str = "account",
    pw_hash: str = "",
) -> dict:
    clean_name = " ".join((name or "").split()) or email.split("@")[0].title()
    first_name = clean_name.split(" ")[0]
    initial = (first_name[:1] or "S").upper()
    return {
        "user_key": user_key,
        "name": clean_name,
        "first_name": first_name,
        "email": email.strip().lower(),
        "initial": initial,
        "avatar_color": avatar_color or pick_avatar_color(email or clean_name),
        "provider": provider,
        "pw_hash": pw_hash,
    }


def strip_sensitive_user(user: dict | None) -> dict | None:
    """Return user profile safe for UI rendering."""
    if not user:
        return None
    return {
        "user_key": user.get("user_key", _GUEST_KEY),
        "name": user.get("name", "Explorer"),
        "first_name": user.get("first_name", "Explorer"),
        "email": user.get("email", ""),
        "initial": user.get("initial", "S"),
        "avatar_color": user.get("avatar_color", "#4285F4"),
        "provider": user.get("provider", "account"),
    }


def upsert_account_record(user: dict) -> None:
    """Ensure an account record restored from browser memory also exists in local SQLite."""
    if not user or not user.get("email") or user.get("user_key") == _GUEST_KEY:
        return
    with _ensure_db() as conn:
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
            (
                user["user_key"],
                user["email"].strip().lower(),
                user["name"],
                user.get("pw_hash", ""),
                user.get("avatar_color", "#4285F4"),
                user.get("provider", "account"),
                time.time(),
            ),
        )
        conn.commit()


def register_user(name: str, email: str, password: str) -> tuple[bool, str, dict | None]:
    clean_name = " ".join((name or "").split())
    clean_email = (email or "").strip().lower()
    if len(clean_name) < 2:
        return False, "Please enter your name (at least 2 characters).", None
    if not _EMAIL_RE.match(clean_email):
        return False, "Please enter a valid email address.", None
    if len(password or "") < 4:
        return False, "Please choose a password of at least 4 characters.", None

    ukey = user_key_for_email(clean_email)
    pw_hash = hash_password(password)
    color = pick_avatar_color(clean_email)

    with _ensure_db() as conn:
        existing = conn.execute(
            "SELECT user_key FROM users WHERE email = ?", (clean_email,)
        ).fetchone()
        if existing:
            return False, "An account with this email already exists. Please sign in instead.", None
        conn.execute(
            """
            INSERT INTO users (user_key, email, name, pw_hash, avatar_color, provider, created_at)
            VALUES (?, ?, ?, ?, ?, 'account', ?)
            """,
            (ukey, clean_email, clean_name, pw_hash, color, time.time()),
        )
        conn.commit()

    user_obj = build_public_user(
        user_key=ukey,
        name=clean_name,
        email=clean_email,
        avatar_color=color,
        provider="account",
        pw_hash=pw_hash,
    )
    return True, "Account created and signed in.", user_obj


def authenticate_user(
    email: str,
    password: str,
    client_saved_accounts: list[dict] | None = None,
) -> tuple[bool, str, dict | None]:
    clean_email = (email or "").strip().lower()
    if not _EMAIL_RE.match(clean_email):
        return False, "Please enter a valid email address.", None
    if not password:
        return False, "Please enter your password.", None

    with _ensure_db() as conn:
        row = conn.execute(
            "SELECT user_key, email, name, pw_hash, avatar_color, provider FROM users WHERE email = ?",
            (clean_email,),
        ).fetchone()

    if row:
        ukey, db_email, name, pw_hash, color, provider = row
        if not verify_password(password, pw_hash):
            return False, "Incorrect password for this account.", None
        return True, "Signed in.", build_public_user(
            user_key=ukey,
            name=name,
            email=db_email,
            avatar_color=color,
            provider=provider,
            pw_hash=pw_hash,
        )

    # Fallback check against browser-persisted device accounts (survives ephemeral server resets)
    for acc in client_saved_accounts or []:
        if (acc.get("email") or "").strip().lower() == clean_email:
            pw_hash = acc.get("pw_hash", "")
            if pw_hash and verify_password(password, pw_hash):
                restored = build_public_user(
                    user_key=acc.get("user_key") or user_key_for_email(clean_email),
                    name=acc.get("name", clean_email.split("@")[0]),
                    email=clean_email,
                    avatar_color=acc.get("avatar_color"),
                    provider=acc.get("provider", "account"),
                    pw_hash=pw_hash,
                )
                upsert_account_record(restored)
                return True, "Signed in.", restored
            return False, "Incorrect password for this account.", None

    return False, "No account found for that email. Switch to Create account to register.", None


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


def serialize_messages(messages: list[dict]) -> list[dict]:
    out: list[dict] = []
    for m in messages or []:
        entry: dict = {
            "role": m.get("role", "user"),
            "content": str(m.get("content", "")),
        }
        img_bytes = m.get("image_bytes")
        if img_bytes:
            b64 = _compress_image_to_b64(bytes(img_bytes))
            if b64:
                entry["image_b64"] = b64
        elif m.get("image_b64"):
            entry["image_b64"] = m["image_b64"]
        out.append(entry)
    return out


def deserialize_messages(items: list[dict]) -> list[dict]:
    out: list[dict] = []
    for m in items or []:
        entry: dict = {
            "role": m.get("role", "user"),
            "content": str(m.get("content", "")),
        }
        b64 = m.get("image_b64")
        if isinstance(b64, str) and b64:
            try:
                entry["image_bytes"] = base64.b64decode(b64)
            except Exception:
                pass
        out.append(entry)
    return out


def serialize_conversations(convs: list[dict]) -> list[dict]:
    out: list[dict] = []
    for c in (convs or [])[:_MAX_PERSISTED_CONVS]:
        if not c or not c.get("id"):
            continue
        out.append(
            {
                "id": str(c["id"]),
                "title": str(c.get("title") or "New STEM chat"),
                "pinned": bool(c.get("pinned", False)),
                "updated": float(c.get("updated") or 0.0),
                "messages": serialize_messages(c.get("messages") or []),
            }
        )
    return out


def deserialize_conversations(convs: list[dict]) -> list[dict]:
    out: list[dict] = []
    for c in (convs or [])[:_MAX_PERSISTED_CONVS]:
        if not c or not c.get("id"):
            continue
        out.append(
            {
                "id": str(c["id"]),
                "title": str(c.get("title") or "New STEM chat"),
                "pinned": bool(c.get("pinned", False)),
                "updated": float(c.get("updated") or 0.0),
                "messages": deserialize_messages(c.get("messages") or []),
            }
        )
    return out


def load_workspace(user_key: str) -> dict | None:
    ukey = user_key or _GUEST_KEY
    with _ensure_db() as conn:
        row = conn.execute(
            "SELECT payload_json FROM workspaces WHERE user_key = ?", (ukey,)
        ).fetchone()
    if not row:
        return None
    try:
        data = json.loads(row[0])
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def save_workspace(user_key: str, payload: dict) -> dict:
    ukey = user_key or _GUEST_KEY
    normalized = {
        "conversations": serialize_conversations(payload.get("conversations") or []),
        "currentConvId": payload.get("currentConvId"),
        "tutorLevel": payload.get("tutorLevel") or "Undergraduate",
        "tutorStyle": payload.get("tutorStyle") or "Step-by-step",
        "subjectFocus": payload.get("subjectFocus") or "all",
        "activeModel": payload.get("activeModel") or "gemini-3.5-flash",
        "updatedAt": float(payload.get("updatedAt") or time.time()),
    }
    raw_json = json.dumps(normalized, ensure_ascii=False)
    with _ensure_db() as conn:
        conn.execute(
            """
            INSERT INTO workspaces (user_key, payload_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(user_key) DO UPDATE SET
                payload_json = excluded.payload_json,
                updated_at = excluded.updated_at
            """,
            (ukey, raw_json, normalized["updatedAt"]),
        )
        conn.commit()
    return normalized


def merge_conversation_lists(primary: list[dict], secondary: list[dict]) -> list[dict]:
    by_id: dict[str, dict] = {}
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
    merged_list = sorted(
        by_id.values(),
        key=lambda item: float(item.get("updated") or 0.0),
        reverse=True,
    )
    return merged_list[:_MAX_PERSISTED_CONVS]


def merge_workspaces(server_ws: dict | None, client_ws: dict | None) -> dict:
    s = server_ws if isinstance(server_ws, dict) else {}
    c = client_ws if isinstance(client_ws, dict) else {}
    s_ts = float(s.get("updatedAt") or 0.0)
    c_ts = float(c.get("updatedAt") or 0.0)
    newer, older = (c, s) if c_ts >= s_ts else (s, c)

    merged_convs = merge_conversation_lists(
        newer.get("conversations") or [],
        older.get("conversations") or [],
    )
    valid_ids = {item["id"] for item in merged_convs}
    if "currentConvId" in newer:
        cur_id = newer.get("currentConvId")
        if cur_id not in valid_ids:
            cur_id = None
    elif "currentConvId" in older and older.get("currentConvId") in valid_ids:
        cur_id = older.get("currentConvId")
    else:
        cur_id = None

    return {
        "conversations": merged_convs,
        "currentConvId": cur_id,
        "tutorLevel": newer.get("tutorLevel") or older.get("tutorLevel") or "Undergraduate",
        "tutorStyle": newer.get("tutorStyle") or older.get("tutorStyle") or "Step-by-step",
        "subjectFocus": newer.get("subjectFocus") or older.get("subjectFocus") or "all",
        "activeModel": newer.get("activeModel") or older.get("activeModel") or "gemini-3.5-flash",
        "updatedAt": max(s_ts, c_ts, time.time()),
    }
