from dataclasses import dataclass
from datetime import datetime
from threading import RLock
from typing import Callable, Dict, Optional, Protocol


@dataclass
class SessionRecord:
    token: str
    user_data: dict
    expires_at: datetime
    jti: Optional[str] = None


class SessionStore(Protocol):
    def create(self, token: str, user_data: dict, expires_at: datetime, jti: Optional[str] = None) -> None:
        ...

    def get(self, token: str) -> Optional[dict]:
        ...

    def revoke(self, token: str) -> None:
        ...

    def is_revoked(self, token_or_jti: str) -> bool:
        ...

    def cleanup_expired(self) -> int:
        ...


class InMemorySessionStore:
    def __init__(
        self,
        maxsize: int = 1000,
        now: Optional[Callable[[], datetime]] = None,
    ):
        self.maxsize = maxsize
        self._now = now or datetime.utcnow
        self._sessions: Dict[str, SessionRecord] = {}
        self._revoked_until: Dict[str, datetime] = {}
        self._lock = RLock()

    def create(self, token: str, user_data: dict, expires_at: datetime, jti: Optional[str] = None) -> None:
        with self._lock:
            self.cleanup_expired()
            if len(self._sessions) >= self.maxsize:
                oldest_token = min(
                    self._sessions,
                    key=lambda item: self._sessions[item].expires_at,
                )
                self._sessions.pop(oldest_token, None)
            self._sessions[token] = SessionRecord(
                token=token,
                user_data=dict(user_data or {}),
                expires_at=expires_at,
                jti=jti,
            )

    def get(self, token: str) -> Optional[dict]:
        with self._lock:
            if self.is_revoked(token):
                return None
            record = self._sessions.get(token)
            if record is None:
                return None
            if self._is_expired(record.expires_at):
                return None
            if record.jti and self.is_revoked(record.jti):
                return None
            return dict(record.user_data)

    def revoke(self, token: str) -> None:
        with self._lock:
            record = self._sessions.pop(token, None)
            expires_at = record.expires_at if record else self._now()
            self._revoked_until[token] = expires_at
            if record and record.jti:
                self._revoked_until[record.jti] = expires_at

    def is_revoked(self, token_or_jti: str) -> bool:
        with self._lock:
            expires_at = self._revoked_until.get(token_or_jti)
            if expires_at is None:
                return False
            if self._is_expired(expires_at):
                self._revoked_until.pop(token_or_jti, None)
                return False
            return True

    def cleanup_expired(self) -> int:
        with self._lock:
            expired_tokens = [
                token
                for token, record in self._sessions.items()
                if self._is_expired(record.expires_at)
            ]
            for token in expired_tokens:
                self._sessions.pop(token, None)

            expired_revocations = [
                key
                for key, expires_at in self._revoked_until.items()
                if self._is_expired(expires_at)
            ]
            for key in expired_revocations:
                self._revoked_until.pop(key, None)

            return len(expired_tokens)

    def _is_expired(self, expires_at: datetime) -> bool:
        return expires_at <= self._now()
