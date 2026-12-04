"""Persistent, privacy-preserving login throttling with layered lockouts."""

from __future__ import annotations

import hashlib
import ipaddress
import math
import re
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from typing import Protocol

from fastapi import Request
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.modules.auth.errors import AuthFailure, ErrorCode
from app.shared.config import Settings, get_settings

WINDOW_SECONDS = 15 * 60
LOCK_DURATIONS = (15 * 60, 30 * 60, 60 * 60, 24 * 60 * 60)
_PHONE_IDENTIFIER = re.compile(r"^[+\d\s().-]+$")


@dataclass(frozen=True)
class LockKey:
    scope: str
    digest: str
    threshold: int
    reason: ErrorCode


@dataclass(frozen=True)
class Blocked:
    reason: ErrorCode
    retry_after: int


class RateLimitStore(Protocol):
    def active_lock(self, keys: list[LockKey], now: int) -> Blocked | None: ...

    def record_failure(self, keys: list[LockKey], now: int) -> None: ...

    def clear(self, keys: list[LockKey]) -> None: ...

    def cleanup(self, now: int) -> int: ...


class MySQLRateLimitStore:
    """MySQL adapter; each row update uses a transaction and SELECT FOR UPDATE."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def active_lock(self, keys: list[LockKey], now: int) -> Blocked | None:
        blocked: list[Blocked] = []
        with self.engine.connect() as connection:
            for key in keys:
                locked_until = connection.execute(
                    text("""SELECT locked_until FROM login_lockouts
                           WHERE scope=:scope AND key_hash=:digest"""),
                    {"scope": key.scope, "digest": key.digest},
                ).scalar_one_or_none()
                if locked_until is None:
                    continue
                if locked_until.tzinfo is None:
                    locked_until = locked_until.replace(tzinfo=UTC)
                remaining = math.ceil(locked_until.timestamp() - now)
                if remaining > 0:
                    blocked.append(Blocked(key.reason, remaining))
        return max(blocked, key=lambda item: item.retry_after) if blocked else None

    def record_failure(self, keys: list[LockKey], now: int) -> None:
        now_dt = datetime.fromtimestamp(now, UTC)
        with self.engine.begin() as connection:
            for key in keys:
                connection.execute(
                    text("""INSERT IGNORE INTO login_lockouts
                        (scope, key_hash, failures, window_start, locked_until, lock_level)
                        VALUES (:scope, :digest, 0, :now, NULL, 0)"""),
                    {"scope": key.scope, "digest": key.digest, "now": now_dt},
                )
                row = (
                    connection.execute(
                        text("""SELECT failures, window_start, locked_until, lock_level
                           FROM login_lockouts
                           WHERE scope=:scope AND key_hash=:digest FOR UPDATE"""),
                        {"scope": key.scope, "digest": key.digest},
                    )
                    .mappings()
                    .one()
                )
                locked_until = row["locked_until"]
                if locked_until is not None:
                    aware_locked_until = (
                        locked_until.replace(tzinfo=UTC)
                        if locked_until.tzinfo is None
                        else locked_until
                    )
                    if aware_locked_until.timestamp() > now:
                        continue

                window_start = row["window_start"]
                window_epoch = int(
                    (
                        window_start.replace(tzinfo=UTC)
                        if window_start.tzinfo is None
                        else window_start
                    ).timestamp()
                )
                failures = int(row["failures"])
                level = int(row["lock_level"])
                if now - window_epoch >= WINDOW_SECONDS:
                    failures = 0
                    window_start = now_dt
                last_lock_epoch = 0
                if locked_until is not None and level > 0:
                    last_lock_epoch = (
                        int(aware_locked_until.timestamp())
                        - LOCK_DURATIONS[min(level, len(LOCK_DURATIONS)) - 1]
                    )
                if last_lock_epoch and now - last_lock_epoch >= 24 * 60 * 60:
                    level = 0
                failures += 1
                new_lock: datetime | None = None
                if failures >= key.threshold:
                    level = min(level + 1, len(LOCK_DURATIONS))
                    new_lock = datetime.fromtimestamp(now + LOCK_DURATIONS[level - 1], UTC)
                    failures = 0
                    window_start = now_dt
                connection.execute(
                    text("""UPDATE login_lockouts SET failures=:failures, window_start=:window,
                              locked_until=:locked, lock_level=:level
                           WHERE scope=:scope AND key_hash=:digest"""),
                    {
                        "failures": failures,
                        "window": window_start,
                        "locked": new_lock if new_lock is not None else locked_until,
                        "level": level,
                        "scope": key.scope,
                        "digest": key.digest,
                    },
                )

    def clear(self, keys: list[LockKey]) -> None:
        with self.engine.begin() as connection:
            for key in keys:
                connection.execute(
                    text("DELETE FROM login_lockouts WHERE scope=:scope AND key_hash=:digest"),
                    {"scope": key.scope, "digest": key.digest},
                )

    def cleanup(self, now: int) -> int:
        cutoff = datetime.fromtimestamp(now - 24 * 60 * 60, UTC)
        with self.engine.begin() as connection:
            result = connection.execute(
                text("""DELETE FROM login_lockouts
                       WHERE (locked_until IS NULL AND window_start < :cutoff)
                          OR (locked_until IS NOT NULL AND locked_until < :cutoff)"""),
                {"cutoff": cutoff},
            )
            return result.rowcount or 0


class LoginRateLimiter:
    def __init__(self, store: RateLimitStore) -> None:
        self.store = store

    def check(self, identifier: str, client_ip: str) -> None:
        blocked = self.store.active_lock(self._keys(identifier, client_ip), int(time.time()))
        if blocked:
            raise AuthFailure(blocked.reason, retry_after=blocked.retry_after)

    def failed(self, identifier: str, client_ip: str) -> None:
        self.store.record_failure(self._keys(identifier, client_ip), int(time.time()))

    def succeeded(self, identifier: str, client_ip: str) -> None:
        keys = self._keys(identifier, client_ip)
        self.store.clear([key for key in keys if key.scope == "identifier_ip"])

    def _keys(self, identifier: str, client_ip: str) -> list[LockKey]:
        normalized = identifier.strip().casefold()
        if _PHONE_IDENTIFIER.fullmatch(normalized) and any(char.isdigit() for char in normalized):
            normalized = re.sub(r"[\s().-]", "", normalized)
        identifier_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        ip_hash = hashlib.sha256(client_ip.encode("ascii")).hexdigest()
        combined_hash = hashlib.sha256(f"{identifier_hash}:{ip_hash}".encode("ascii")).hexdigest()
        return [
            LockKey("identifier_ip", combined_hash, 5, ErrorCode.LOCK_IDENTIFIER_IP),
            LockKey("account", identifier_hash, 20, ErrorCode.LOCK_ACCOUNT),
            LockKey("ip", ip_hash, 30, ErrorCode.LOCK_IP),
        ]


class RegistrationRateLimiter:
    """Small per-process registration window keyed by the resolved client IP."""

    def __init__(self, limit: int = 5, window_seconds: int = 15 * 60) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._attempts: dict[str, list[float]] = {}
        self._lock = threading.Lock()
        self._checks = 0

    def check(self, client_ip: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._checks += 1
            if self._checks % 128 == 0:
                cutoff = now - self.window_seconds
                self._attempts = {
                    ip: [attempt for attempt in attempts if attempt >= cutoff]
                    for ip, attempts in self._attempts.items()
                    if any(attempt >= cutoff for attempt in attempts)
                }
            attempts = [
                attempt for attempt in self._attempts.get(client_ip, [])
                if now - attempt < self.window_seconds
            ]
            if len(attempts) >= self.limit:
                retry_after = max(1, int(self.window_seconds - (now - attempts[0])))
                raise AuthFailure(ErrorCode.AUTH_RATE_LIMITED, retry_after=retry_after)
            attempts.append(now)
            self._attempts[client_ip] = attempts


def get_registration_rate_limiter(request: Request) -> RegistrationRateLimiter:
    limiter = getattr(request.app.state, "registration_rate_limiter", None)
    if not isinstance(limiter, RegistrationRateLimiter):
        limiter = RegistrationRateLimiter()
        request.app.state.registration_rate_limiter = limiter
    return limiter


def get_client_ip(request: Request, settings: Settings) -> str:
    peer = request.client.host if request.client else "127.0.0.1"
    try:
        peer_ip = ipaddress.ip_address(peer)
    except ValueError:
        return "127.0.0.1"
    if not _is_trusted_peer(peer_ip, settings.trusted_proxy_cidrs):
        return peer_ip.compressed
    forwarded = [
        request.headers.get("CF-Connecting-IP", ""),
        request.headers.get("X-Forwarded-For", "").split(",")[0],
    ]
    for candidate in forwarded:
        try:
            return ipaddress.ip_address(candidate.strip()).compressed
        except ValueError:
            continue
    return peer_ip.compressed


def _is_trusted_peer(peer: ipaddress.IPv4Address | ipaddress.IPv6Address, cidrs: str) -> bool:
    for item in cidrs.split(","):
        try:
            if peer in ipaddress.ip_network(item.strip(), strict=False):
                return True
        except ValueError:
            continue
    return False


@lru_cache(maxsize=4)
def _store(url: str) -> MySQLRateLimitStore:
    return MySQLRateLimitStore(create_engine(url, pool_pre_ping=True))


def get_rate_limit_store() -> RateLimitStore:
    url = get_settings().database_url
    if not url:
        raise RuntimeError("DATABASE_URL no está configurada para rate limiting.")
    return _store(url)


def cleanup_expired_lockouts() -> int:
    return get_rate_limit_store().cleanup(int(time.time()))
