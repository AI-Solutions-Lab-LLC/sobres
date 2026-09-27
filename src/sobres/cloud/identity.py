"""Firebase Authentication adapter for the ``IdentityVerifier`` port (ADR 0001).

The browser's Firebase ID token is a JWT signed by Google's securetoken keys.
``google-auth`` (from the ``cloud`` extra) fetches those public keys, checks
the signature, expiry and audience; this adapter adds the issuer, the subject,
the sign-in freshness and the verified-email requirement, and maps the claims
to the port's :class:`~sobres.api.identity.Identity`. No library type leaves
this module.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from typing import Any

from sobres.api.identity import Identity, IdentityError
from sobres.core.errors import ConfigurationError

MAX_AUTH_AGE_S = 5 * 60
"""A session is minted only from a *recent* sign-in, not a long-lived cached token."""

Claims = Mapping[str, Any]


def issuer_for(project: str) -> str:
    return f"https://securetoken.google.com/{project}"


def _google_verify(project: str) -> Callable[[str], Claims]:
    try:
        from google.auth.transport import requests as google_requests
        from google.oauth2 import id_token as google_id_token
    except ImportError as exc:  # pragma: no cover - the [cloud] extra installs it
        raise ConfigurationError(
            "google-auth is not installed; the firebase auth backend needs it",
            hint="run: pip install 'sobres[cloud]'",
        ) from exc
    request = google_requests.Request()
    verified: Callable[..., Any] = google_id_token.verify_firebase_token  # untyped upstream

    def verify(token: str) -> Claims:
        claims: Any = verified(token, request, audience=project)
        return dict(claims)

    return verify


class FirebaseIdentityVerifier:
    """Verify a Firebase ID token for one project and return who signed in."""

    def __init__(
        self,
        project: str,
        *,
        verify: Callable[[str], Claims] | None = None,
        clock: Callable[[], float] = time.time,
        max_auth_age_s: int = MAX_AUTH_AGE_S,
    ) -> None:
        self.project = project
        self._verify = verify or _google_verify(project)
        self._clock = clock
        self._max_auth_age_s = max_auth_age_s

    def verify(self, id_token: str) -> Identity:
        if not id_token or not isinstance(id_token, str):
            raise IdentityError("no identity token presented")
        try:
            claims = self._verify(id_token)
        except ValueError as exc:  # google-auth's rejection: signature, expiry, audience
            raise IdentityError(f"identity token rejected: {exc}") from exc
        if claims.get("iss") != issuer_for(self.project):
            raise IdentityError("identity token was issued for another project")
        if claims.get("aud") != self.project:
            raise IdentityError("identity token audience is not this project")
        subject = str(claims.get("sub") or "")
        if not subject:
            raise IdentityError("identity token carries no subject")
        auth_time = claims.get("auth_time")
        fresh = isinstance(auth_time, int | float) and (
            self._clock() - auth_time <= self._max_auth_age_s
        )
        if not fresh:
            raise IdentityError("sign in again: the identity token is not from a recent sign-in")
        firebase = claims.get("firebase")
        provider = "unknown"
        if isinstance(firebase, Mapping):
            provider = str(firebase.get("sign_in_provider") or "unknown")
        return Identity(
            subject=subject,
            email=str(claims.get("email") or ""),
            email_verified=bool(claims.get("email_verified", False)),
            provider=provider,
        )
