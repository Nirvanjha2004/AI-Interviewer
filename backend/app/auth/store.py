from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

from pydantic import BaseModel

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD_LEN = 8
# scrypt parameters (~16 MB memory, fast enough for a login request)
_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1


class AuthError(ValueError):
    """Bad sign-up input (invalid email, weak password, email already taken)."""

    def __init__(self, message: str, code: str = "invalid") -> None:
        super().__init__(message)
        self.code = code


class User(BaseModel):
    id: str
    email: str
    created_at: float


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P)
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt_hex, digest_hex = stored.split("$")
        digest = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt_hex), n=int(n), r=int(r), p=int(p)
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), digest_hex)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def normalize_email(email: str) -> str:
    return email.strip().lower()


class AuthStore:
    """Users and login sessions in SQLite. Only password hashes and token hashes are stored."""

    def __init__(self, db_path: str = ":memory:", session_ttl_s: float = 30 * 24 * 3600) -> None:
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.session_ttl_s = session_ttl_s
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id),
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL
            );
            """
        )
        # Clerk login: the Clerk user id of a linked account (added after the first release).
        columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(users)")}
        if "clerk_id" not in columns:
            self._conn.execute("ALTER TABLE users ADD COLUMN clerk_id TEXT")
        self._conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_clerk ON users(clerk_id)")
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def create_user(self, email: str, password: str) -> User:
        email = normalize_email(email)
        if not EMAIL_RE.match(email) or len(email) > 254:
            raise AuthError("Please enter a valid email address.")
        if len(password) < MIN_PASSWORD_LEN:
            raise AuthError(f"Password must be at least {MIN_PASSWORD_LEN} characters.")
        if len(password) > 256:
            raise AuthError("Password is too long.")
        user = User(id=f"usr_{uuid.uuid4().hex[:12]}", email=email, created_at=time.time())
        with self._lock:
            try:
                self._conn.execute(
                    "INSERT INTO users (id, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
                    (user.id, user.email, _hash_password(password), user.created_at),
                )
                self._conn.commit()
            except sqlite3.IntegrityError as exc:
                raise AuthError("An account with this email already exists.", code="taken") from exc
        return user

    def authenticate(self, email: str, password: str) -> Optional[User]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM users WHERE email = ?", (normalize_email(email),)
            ).fetchone()
        if row is None or not _verify_password(password, row["password_hash"]):
            return None
        return User(id=row["id"], email=row["email"], created_at=row["created_at"])

    def create_session(self, user_id: str) -> str:
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self._lock:
            self._conn.execute(
                "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                (_token_hash(token), user_id, now, now + self.session_ttl_s),
            )
            self._conn.commit()
        return token

    def user_for_token(self, token: str) -> Optional[User]:
        if not token:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT u.id, u.email, u.created_at, s.expires_at FROM sessions s"
                " JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?",
                (_token_hash(token),),
            ).fetchone()
        if row is None or row["expires_at"] <= time.time():
            return None
        return User(id=row["id"], email=row["email"], created_at=row["created_at"])

    def revoke(self, token: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))
            self._conn.commit()

    # ── Clerk ────────────────────────────────────────────────────────────

    @staticmethod
    def _user(row: sqlite3.Row) -> User:
        return User(id=row["id"], email=row["email"], created_at=row["created_at"])

    def user_for_clerk(self, clerk_id: str) -> Optional[User]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM users WHERE clerk_id = ?", (clerk_id,)).fetchone()
        return self._user(row) if row else None

    def link_clerk_user(self, clerk_id: str, email: str, email_verified: bool) -> User:
        """The Callback user for a Clerk user, made on first sign-in.

        An existing account with the same email is linked, so its history and notebook carry
        over. That needs an email Clerk has verified, or anyone could take over an account.
        """
        email = normalize_email(email)
        with self._lock:
            known = self.user_for_clerk(clerk_id)
            if known is not None:
                return known
            if not email_verified or not EMAIL_RE.match(email):
                raise AuthError("Please verify your email address first.", code="unverified")
            row = self._conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
            if row is not None:
                if row["clerk_id"] is not None:
                    raise AuthError("This email belongs to another account.", code="taken")
                self._conn.execute("UPDATE users SET clerk_id = ? WHERE id = ?", (clerk_id, row["id"]))
                self._conn.commit()
                return self._user(row)
            user = User(id=f"usr_{uuid.uuid4().hex[:12]}", email=email, created_at=time.time())
            # No password: this account signs in through Clerk only.
            self._conn.execute(
                "INSERT INTO users (id, email, password_hash, created_at, clerk_id) VALUES (?, ?, '', ?, ?)",
                (user.id, user.email, user.created_at, clerk_id),
            )
            self._conn.commit()
            return user
