"""Managed sign-in for the hosted profile (0018 D3, ADR 0001).

The browser signs in with Firebase Authentication (Google, or an emailed
link) and hands the resulting ID token to ``POST /api/v1/auth/session``. The
server verifies that token through an :class:`IdentityVerifier` — the Firebase
adapter lives in ``sobres.cloud.identity``; tests use a fake — admits only a
*verified* email address that the allowlist names, and answers with a signed,
HttpOnly, SameSite=Strict session cookie. Nothing in this module talks to the
network: it is the allowlist, the session codec and the roles.

Sessions are HMAC-SHA256 over a compact JSON payload, keyed by
``session_signing_key`` (one random value per environment). Each session
carries its own CSRF token, which the page must echo in ``X-CSRF-Token`` on
every state-changing request; a cookie alone never mutates anything.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from sobres.core.errors import ConfigurationError, SobresError

Role = Literal["owner", "viewer"]
ROLES: tuple[Role, ...] = ("owner", "viewer")

SESSION_COOKIE = "sobres_session"
CSRF_HEADER = "X-CSRF-Token"
SESSION_TTL_S = 8 * 60 * 60
"""Bounded browser sessions: sign in again after a working day."""
MIN_SIGNING_KEY_CHARS = 32
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class IdentityError(SobresError):
    """An identity token that could not be verified; the browser sees a 401."""


@dataclass(frozen=True)
class Identity:
    """What the identity provider vouched for. Roles are never in here."""

    subject: str
    email: str
    email_verified: bool
    provider: str


class IdentityVerifier(Protocol):
    """Verifies an identity token's signature, audience, issuer and freshness."""

    def verify(self, id_token: str) -> Identity: ...


@dataclass(frozen=True)
class Allowlist:
    """Verified email address → role. Nobody outside it gets a session."""

    roles: dict[str, Role]

    @classmethod
    def parse(cls, text: str | None) -> Allowlist:
        """``a@x.com:owner,b@y.com`` → roles; an unnamed role is ``viewer``."""
        roles: dict[str, Role] = {}
        for raw in (text or "").split(","):
            entry = raw.strip()
            if not entry:
                continue
            address, _, role = entry.partition(":")
            address = address.strip().lower()
            role = role.strip().lower() or "viewer"
            if not _EMAIL.match(address):
                raise ConfigurationError(
                    f"auth_allowlist entry {entry!r} is not an email address",
                    hint="entries look like you@example.com:owner or them@example.com",
                )
            if role not in ROLES:
                raise ConfigurationError(
                    f"auth_allowlist entry {entry!r} names an unknown role {role!r}",
                    hint="roles are owner or viewer (the default)",
                )
            roles[address] = "owner" if role == "owner" else "viewer"
        return cls(roles)

    def role_for(self, email: str) -> Role | None:
        return self.roles.get(email.strip().lower())

    def __len__(self) -> int:
        return len(self.roles)

    @property
    def owners(self) -> int:
        return sum(1 for r in self.roles.values() if r == "owner")


@dataclass(frozen=True)
class Session:
    subject: str
    email: str
    role: Role
    provider: str
    csrf: str
    issued_at: int
    expires_at: int

    def to_payload(self) -> dict[str, Any]:
        return {
            "sub": self.subject,
            "email": self.email,
            "role": self.role,
            "prv": self.provider,
            "csrf": self.csrf,
            "iat": self.issued_at,
            "exp": self.expires_at,
        }

    @classmethod
    def from_payload(cls, data: dict[str, Any]) -> Session:
        role = data["role"]
        if role not in ROLES:
            raise ValueError("unknown role")
        return cls(
            subject=str(data["sub"]),
            email=str(data["email"]),
            role=role,
            provider=str(data.get("prv", "")),
            csrf=str(data["csrf"]),
            issued_at=int(data["iat"]),
            expires_at=int(data["exp"]),
        )


def validate_signing_key(value: str | None) -> str:
    """The key must exist and carry real entropy; a short one is a configuration error."""
    if not value or len(value) < MIN_SIGNING_KEY_CHARS:
        raise ConfigurationError(
            "session_signing_key is missing or shorter than 32 characters",
            hint='generate one: python -c "import secrets; print(secrets.token_urlsafe(32))"',
        )
    return value


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class SessionCodec:
    """Issue and read signed session tokens. Tampering, a foreign key or expiry → None."""

    def __init__(self, signing_key: str) -> None:
        self._key = hashlib.sha256(validate_signing_key(signing_key).encode()).digest()

    def _sign(self, payload: str) -> str:
        return _b64(hmac.new(self._key, payload.encode(), hashlib.sha256).digest())

    def issue(
        self, identity: Identity, role: Role, *, now: int, ttl_s: int = SESSION_TTL_S
    ) -> tuple[str, Session]:
        session = Session(
            subject=identity.subject,
            email=identity.email.lower(),
            role=role,
            provider=identity.provider,
            csrf=secrets.token_urlsafe(24),
            issued_at=now,
            expires_at=now + ttl_s,
        )
        payload = _b64(json.dumps(session.to_payload(), separators=(",", ":")).encode())
        return f"{payload}.{self._sign(payload)}", session

    def decode(self, token: str | None, *, now: int) -> Session | None:
        if not token or "." not in token:
            return None
        payload, _, signature = token.rpartition(".")
        if not hmac.compare_digest(self._sign(payload), signature):
            return None
        try:
            session = Session.from_payload(json.loads(_unb64(payload)))
        except (ValueError, KeyError, TypeError):
            return None
        if session.expires_at <= now:
            return None
        return session


def csrf_matches(session: Session, presented: str | None) -> bool:
    return bool(presented) and hmac.compare_digest(session.csrf, presented or "")
