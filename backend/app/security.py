"""Password hashing and random tokens."""

import hashlib
import secrets
import threading

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()
# One hash needs 64 MB on purpose, to slow down guessing. Forty at once would crash our server.
_two_at_a_time = threading.Semaphore(2)
# Checked when an email does not exist, so both kinds of failed login take the same time.
_DUMMY_HASH = _hasher.hash("no-such-user")


def hash_password(password: str) -> str:
    with _two_at_a_time:
        return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        with _two_at_a_time:
            _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None


def new_token(prefix: str) -> str:
    """An unguessable token: 32 random bytes, with a prefix that shows what it is for."""
    return f"{prefix}_{secrets.token_urlsafe(32)}"


def hash_token(token: str) -> str:
    # Plain SHA-256 is enough here. Slow hashing protects guessable passwords, and 32 random
    # bytes cannot be guessed.
    return hashlib.sha256(token.encode()).hexdigest()
