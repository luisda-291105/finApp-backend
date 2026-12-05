"""Password hashing and legacy verification owned by the usuarios module."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from threading import BoundedSemaphore, Lock

from pwdlib import PasswordHash
from pwdlib.exceptions import PwdlibError
from pwdlib.hashers.bcrypt import BcryptHasher

from app.shared.config import get_settings

_ARGON2_RUNTIME_LOCK = Lock()
_ARGON2_RUNTIMES: dict[int, tuple[PasswordHash, BoundedSemaphore, str]] = {}


def _argon2_runtime(
    concurrency: int,
) -> tuple[PasswordHash, BoundedSemaphore, str]:
    with _ARGON2_RUNTIME_LOCK:
        runtime = _ARGON2_RUNTIMES.get(concurrency)
        if runtime is None:
            hasher = PasswordHash.recommended()
            slots = BoundedSemaphore(concurrency)
            with slots:
                dummy_hash = hasher.hash(secrets.token_urlsafe(32))
            runtime = (hasher, slots, dummy_hash)
            _ARGON2_RUNTIMES[concurrency] = runtime
        return runtime


class PasswordVerifier:
    PBKDF2_PREFIX = "pbkdf2$"
    ITERATIONS = 210_000
    SALT_BYTES = 16
    HASH_BYTES = 32

    def __init__(
        self, write_format: str | None = None, max_concurrency: int | None = None
    ) -> None:
        concurrency = (
            max_concurrency
            if max_concurrency is not None
            else get_settings().password_hash_max_concurrency
        )
        self._argon2, self._argon2_slots, self.dummy_hash = _argon2_runtime(concurrency)
        self._bcrypt = BcryptHasher()
        self.legacy_support_enabled = True
        self.write_format = write_format or get_settings().password_hash_write

    def disable_legacy_support(self) -> None:
        self.legacy_support_enabled = False

    def hash_password(self, password: str) -> str:
        if self.write_format == "argon2id":
            with self._argon2_slots:
                return self._argon2.hash(password)
        if self.write_format != "pbkdf2":
            raise ValueError("PASSWORD_HASH_WRITE debe ser 'pbkdf2' o 'argon2id'.")
        return self.hash_pbkdf2(password)

    def hash_pbkdf2(self, password: str, salt: bytes | None = None) -> str:
        actual_salt = salt or secrets.token_bytes(self.SALT_BYTES)
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            actual_salt,
            self.ITERATIONS,
            dklen=self.HASH_BYTES,
        )
        return (
            f"{self.PBKDF2_PREFIX}{base64.b64encode(actual_salt).decode('ascii')}"
            f"${base64.b64encode(digest).decode('ascii')}"
        )

    def verify_and_check(self, password: str, stored: str | None) -> tuple[bool, bool]:
        """Return (verified, should_rehash); unknown and malformed hashes fail closed."""
        if stored is None:
            return False, False
        if stored.startswith(self.PBKDF2_PREFIX):
            if not self.legacy_support_enabled:
                return False, False
            verified = self._verify_pbkdf2(password, stored)
            return verified, verified and self.write_format != "pbkdf2"
        if stored.startswith(("$2a$", "$2b$", "$2y$")):
            if not self.legacy_support_enabled:
                return False, False
            try:
                verified = self._bcrypt.verify(password, stored)
                return verified, verified
            except (PwdlibError, ValueError, TypeError):
                return False, False
        if stored.startswith("$argon2"):
            try:
                with self._argon2_slots:
                    verified, replacement = self._argon2.verify_and_update(password, stored)
                return verified, verified and (
                    self.write_format != "argon2id" or replacement is not None
                )
            except (PwdlibError, ValueError, TypeError):
                return False, False
        if not self.legacy_support_enabled:
            return False, False
        try:
            matches = hmac.compare_digest(password.encode("utf-8"), stored.encode("utf-8"))
        except (UnicodeError, TypeError):
            return False, False
        return matches, matches

    def verify_dummy(self, password: str) -> None:
        try:
            with self._argon2_slots:
                self._argon2.verify(password, self.dummy_hash)
        except (PwdlibError, ValueError, TypeError):
            pass

    def _verify_pbkdf2(self, password: str, stored: str) -> bool:
        try:
            parts = stored.split("$", 2)
            if len(parts) != 3 or parts[0] != "pbkdf2":
                return False
            salt = base64.b64decode(parts[1], validate=True)
            expected = base64.b64decode(parts[2], validate=True)
            if len(salt) != self.SALT_BYTES or len(expected) != self.HASH_BYTES:
                return False
            actual = hashlib.pbkdf2_hmac(
                "sha256",
                password.encode("utf-8"),
                salt,
                self.ITERATIONS,
                dklen=self.HASH_BYTES,
            )
            return hmac.compare_digest(actual, expected)
        except (ValueError, TypeError, UnicodeError):
            return False
