"""MongoDB-backed user authentication and session storage for FAXX."""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from app.config import MONGODB_DB_NAME, MONGODB_URI

_mongo_client: Any = None
_mongo_db: Any = None


def is_mongo_auth_enabled() -> bool:
    """Return True when MONGODB_URI is configured."""
    return bool(MONGODB_URI)


def get_mongo_db():
    """Return a cached PyMongo database handle and ensure auth indexes exist."""
    global _mongo_client, _mongo_db
    if _mongo_db is not None:
        return _mongo_db
    if not MONGODB_URI:
        raise RuntimeError("MONGODB_URI is not configured.")
    try:
        from pymongo import MongoClient
    except ImportError as exc:
        raise RuntimeError(
            "pymongo is required when MONGODB_URI is set. Run: pip install -r requirements.txt"
        ) from exc

    _mongo_client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=5000)
    db = _mongo_client[MONGODB_DB_NAME]
    db["users"].create_index("email", unique=True)
    db["user_sessions"].create_index("token", unique=True)
    _mongo_db = db
    return _mongo_db


def register_user_mongo(
    name: str,
    email: str,
    password: str,
    hash_password_fn: Callable[[str], str],
    db: Any = None,
) -> dict:
    """Create a user document in MongoDB and issue a session token."""
    database = db if db is not None else get_mongo_db()
    clean_email = email.strip().lower()
    clean_name = name.strip()
    now = datetime.now(timezone.utc).isoformat()
    user_id = uuid.uuid4().hex[:12]
    token = secrets.token_urlsafe(32)

    if database["users"].find_one({"email": clean_email}, {"_id": 1}):
        raise ValueError("An account with this email already exists.")

    database["users"].insert_one(
        {
            "id": user_id,
            "name": clean_name,
            "email": clean_email,
            "password_hash": hash_password_fn(password),
            "role": "user",
            "created_at": now,
        }
    )
    database["user_sessions"].insert_one(
        {
            "token": token,
            "user_id": user_id,
            "created_at": now,
        }
    )
    return {
        "id": user_id,
        "name": clean_name,
        "email": clean_email,
        "role": "user",
        "token": token,
    }


def login_user_mongo(
    email: str,
    password: str,
    verify_password_fn: Callable[[str, str], bool],
    db: Any = None,
) -> Optional[dict]:
    """Verify MongoDB user credentials and issue a new session token."""
    database = db if db is not None else get_mongo_db()
    clean_email = email.strip().lower()
    row = database["users"].find_one({"email": clean_email})
    if not row or not verify_password_fn(password, row.get("password_hash", "")):
        return None

    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc).isoformat()
    database["user_sessions"].insert_one(
        {
            "token": token,
            "user_id": row["id"],
            "created_at": now,
        }
    )
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "role": row.get("role", "user"),
        "token": token,
    }


def get_user_by_token_mongo(token: Optional[str], db: Any = None) -> Optional[dict]:
    """Return user profile for a Bearer session token stored in MongoDB."""
    if not token:
        return None
    database = db if db is not None else get_mongo_db()
    session = database["user_sessions"].find_one({"token": token})
    if not session:
        return None
    user = database["users"].find_one({"id": session["user_id"]}, {"_id": 0, "password_hash": 0})
    return dict(user) if user else None


def count_users_mongo(db: Any = None) -> int:
    """Return total registered users in MongoDB."""
    database = db if db is not None else get_mongo_db()
    return int(database["users"].count_documents({}))
