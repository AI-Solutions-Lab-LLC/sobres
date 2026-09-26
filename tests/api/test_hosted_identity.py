"""Managed sign-in for the hosted profile (0018 D3, ADR 0001), against a fake verifier.

Scenarios: OH6 Fresh-browser access and internal-request isolation; OH18 Managed
sign-in exchanged for a server session; OH19 Roles gate configuration changes;
OH20 Sessions end and never bypass.

The Firebase adapter (``sobres.cloud.identity``) is proven with an injected claims
function: the server-side rules it adds on top of Google's signature check are the
part that is ours. The fake ``IdentityVerifier`` used for the app tests maps a
token string to an identity, so every admission rule is exercised without the
network. Sessions are ``Secure`` cookies, so the test client speaks https.
"""

from __future__ import annotations

import json
import secrets
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sobres.api import identity as ident
from sobres.api.app import create_app
from sobres.cloud.identity import MAX_AUTH_AGE_S, FirebaseIdentityVerifier, issuer_for
from sobres.core.errors import ConfigurationError

SIGNING_KEY = "k" * 48
OTHER_KEY = "j" * 48
PROJECT = "sobres-hosted-tests"
ALLOWLIST = "Owner@Example.com:owner, viewer@example.com"
BROWSER_KEY = "AIzaFakeBrowserKey"


class FakeVerifier:
    """Token string → identity; anything unknown is a rejected token."""

    def __init__(self) -> None:
        self.people = {
            "owner-token": ident.Identity("sub-owner", "owner@example.com", True, "google.com"),
            "viewer-token": ident.Identity("sub-viewer", "viewer@example.com", True, "emailLink"),
            "stranger-token": ident.Identity("sub-x", "stranger@example.com", True, "google.com"),
            "unverified-token": ident.Identity("sub-u", "owner@example.com", False, "password"),
        }

    def verify(self, id_token: str) -> ident.Identity:
        try:
            return self.people[id_token]
        except KeyError as exc:
            raise ident.IdentityError("bad token") from exc


def _hosted_env(env: dict[str, str], **extra: str) -> dict[str, str]:
    return {
        **env,
        "SOBRES_AUTH_BACKEND": "firebase",
        "SOBRES_AUTH_ALLOWLIST": ALLOWLIST,
        "SOBRES_FIREBASE_WEB_KEY": BROWSER_KEY,
        "SOBRES_GCP_PROJECT": PROJECT,
        "SOBRES_SESSION_SIGNING_KEY": SIGNING_KEY,
        **extra,
    }


@pytest.fixture
def hosted(env: dict[str, str]) -> Iterator[TestClient]:
    environ = _hosted_env(env)
    app = create_app(
        environ,
        require_token=True,  # ignored: managed sign-in replaces the token entirely
        config_path=Path(environ["SOBRES_CONFIG_FILE"]),
        start_worker=False,
        verifier=FakeVerifier(),
    )
    client = TestClient(app, base_url="https://testserver", raise_server_exceptions=False)
    client.__enter__()
    yield client
    client.__exit__(None, None, None)


def _sign_in(client: TestClient, token: str) -> dict[str, Any]:
    response = client.post("/api/v1/auth/session", json={"id_token": token})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


# --------------------------------------------------------------------- OH6 / OH18
def test_allowlisted_sign_in_gets_a_session_and_strangers_do_not(hosted: TestClient) -> None:
    """Scenario: OH6 Fresh-browser access and internal-request isolation; OH18 Managed
    sign-in exchanged for a server session."""
    # A fresh browser: nothing is signed in, and the API is closed.
    assert hosted.get("/api/v1/auth/me").json() == {"signed_in": False, "backend": "firebase"}
    assert hosted.get("/api/v1/commands").status_code == 401
    health = hosted.get("/api/v1/health").json()
    assert health["token_required"] is False
    assert health["auth"] == {
        "backend": "firebase",
        "firebase": {
            "api_key": BROWSER_KEY,
            "auth_domain": f"{PROJECT}.firebaseapp.com",
            "project_id": PROJECT,
        },
    }
    assert SIGNING_KEY not in json.dumps(health)
    # The owner signs in: a Secure, HttpOnly, SameSite=Strict cookie and the CSRF token.
    body = _sign_in(hosted, "owner-token")
    assert body["email"] == "owner@example.com" and body["role"] == "owner"
    assert body["provider"] == "google.com" and body["csrf"]
    assert body["expires_at"] - int(time.time()) <= ident.SESSION_TTL_S
    cookie = hosted.cookies.get(ident.SESSION_COOKIE)
    assert cookie and "." in cookie
    me = hosted.get("/api/v1/auth/me").json()
    assert me["signed_in"] is True and me["role"] == "owner" and me["csrf"] == body["csrf"]
    assert hosted.get("/api/v1/commands").status_code == 200
    # An identity that is not on the allowlist is refused with no cookie set.
    hosted.cookies.clear()
    denied = hosted.post("/api/v1/auth/session", json={"id_token": "stranger-token"})
    assert denied.status_code == 403 and "allowlist" in denied.json()["hint"]
    assert ident.SESSION_COOKIE not in hosted.cookies
    assert hosted.get("/api/v1/commands").status_code == 401
    # A verified address is required, whatever the provider says about the account.
    unverified = hosted.post("/api/v1/auth/session", json={"id_token": "unverified-token"})
    assert unverified.status_code == 403 and "verified" in unverified.json()["hint"]
    # A token that does not verify at all is a 401.
    bad = hosted.post("/api/v1/auth/session", json={"id_token": "garbage"})
    assert bad.status_code == 401 and "sign in again" in bad.json()["hint"]


def test_the_cookie_flags_are_secure_httponly_and_strict(hosted: TestClient) -> None:
    """Scenario: OH18 Managed sign-in exchanged for a server session (cookie flags)."""
    response = hosted.post("/api/v1/auth/session", json={"id_token": "viewer-token"})
    header = response.headers["set-cookie"].lower()
    assert header.startswith(f"{ident.SESSION_COOKIE}=")
    for flag in ("httponly", "secure", "samesite=strict", f"max-age={ident.SESSION_TTL_S}"):
        assert flag in header, flag


def test_sign_in_attempts_are_rate_limited(hosted: TestClient) -> None:
    """Scenario: OH18 Managed sign-in exchanged for a server session (rate limit)."""
    codes = [
        hosted.post("/api/v1/auth/session", json={"id_token": "garbage"}).status_code
        for _ in range(12)
    ]
    assert codes[:10] == [401] * 10 and codes[10:] == [429, 429]


# --------------------------------------------------------------------------- OH19
def test_viewers_read_and_run_but_only_owners_change_configuration(hosted: TestClient) -> None:
    """Scenario: OH19 Roles gate configuration changes."""
    viewer = _sign_in(hosted, "viewer-token")
    assert viewer["role"] == "viewer"
    csrf = {ident.CSRF_HEADER: viewer["csrf"]}
    assert hosted.get("/api/v1/commands").status_code == 200
    assert hosted.get("/api/v1/settings").status_code == 200
    # A registry command is a research action both roles may take.
    ran = hosted.post("/api/v1/doctor", json={"offline": True}, headers=csrf)
    assert ran.status_code == 200, ran.text
    # Configuration and job control need the owner role.
    put = hosted.put("/api/v1/settings", json={"key": "fred_api_key", "value": "abc"}, headers=csrf)
    assert put.status_code == 403 and "owner" in put.json()["hint"]
    cancel = hosted.post("/api/v1/jobs/nope/cancel", json={}, headers=csrf)
    assert cancel.status_code == 403
    # No CSRF token, no mutation — the cookie alone never changes anything.
    naked = hosted.post("/api/v1/doctor", json={"offline": True})
    assert naked.status_code == 403 and "CSRF" in naked.json()["hint"]
    stale = hosted.post("/api/v1/doctor", json={"offline": True}, headers={ident.CSRF_HEADER: "x"})
    assert stale.status_code == 403
    # The owner passes the role gate (the job does not exist, which is the handler's answer).
    hosted.cookies.clear()
    owner = _sign_in(hosted, "owner-token")
    csrf = {ident.CSRF_HEADER: owner["csrf"]}
    cancel = hosted.post("/api/v1/jobs/nope/cancel", json={}, headers=csrf)
    assert cancel.status_code == 400 and "no job" in cancel.json()["error"]


# --------------------------------------------------------------------------- OH20
def test_forged_expired_and_token_sessions_are_refused(hosted: TestClient, env: Any) -> None:
    """Scenario: OH20 Sessions end and never bypass."""
    real = _sign_in(hosted, "owner-token")
    good = hosted.cookies.get(ident.SESSION_COOKIE) or ""
    hosted.cookies.clear()
    owner = ident.Identity("sub-owner", "owner@example.com", True, "google.com")
    forged, _ = ident.SessionCodec(OTHER_KEY).issue(owner, "owner", now=int(time.time()))
    expired, _ = ident.SessionCodec(SIGNING_KEY).issue(
        owner, "owner", now=int(time.time()) - 2 * ident.SESSION_TTL_S
    )
    payload, _, signature = good.rpartition(".")
    tampered = payload[:-2] + ("AA" if payload[-2:] != "AA" else "BB") + "." + signature
    for label, cookie in (("forged", forged), ("expired", expired), ("tampered", tampered)):
        hosted.cookies.set(ident.SESSION_COOKIE, cookie)
        assert hosted.get("/api/v1/commands").status_code == 401, label
        hosted.cookies.clear()
    # The deployment token is not honoured in any form: header, cookie or query string.
    assert hosted.get("/api/v1/commands", headers={"Authorization": "Bearer x"}).status_code == 401
    hosted.cookies.set("sobres_token", "x")
    assert hosted.get("/api/v1/commands").status_code == 401
    hosted.cookies.clear()
    assert hosted.get("/api/v1/commands?token=x").status_code == 401
    login = hosted.post("/api/v1/auth/login", json={"token": "x"})
    assert login.status_code == 401 and "managed sign-in" in login.json()["hint"]
    # Logout clears the session.
    hosted.cookies.set(ident.SESSION_COOKIE, good)
    assert hosted.get("/api/v1/commands").status_code == 200
    out = hosted.post("/api/v1/auth/logout", headers={ident.CSRF_HEADER: real["csrf"]})
    assert out.status_code == 200
    assert f"{ident.SESSION_COOKIE}=" in out.headers["set-cookie"]
    assert (
        "max-age=0" in out.headers["set-cookie"].lower()
        or "expires" in out.headers["set-cookie"].lower()
    )


@pytest.mark.parametrize(
    ("missing", "fix"),
    [
        ("SOBRES_AUTH_ALLOWLIST", "sobres config set auth_allowlist"),
        ("SOBRES_FIREBASE_WEB_KEY", "sobres config set firebase_web_key"),
        ("SOBRES_GCP_PROJECT", "sobres config set gcp_project"),
        ("SOBRES_SESSION_SIGNING_KEY", "sobres config set session_signing_key"),
    ],
)
def test_a_hosted_server_without_its_sign_in_settings_refuses_to_start(
    env: dict[str, str], missing: str, fix: str
) -> None:
    """Scenario: OH20 Sessions end and never bypass (startup half)."""
    environ = _hosted_env(env)
    environ[missing] = ""
    with pytest.raises(ConfigurationError) as exc:
        create_app(
            environ,
            config_path=Path(environ["SOBRES_CONFIG_FILE"]),
            start_worker=False,
            verifier=FakeVerifier(),
        )
    assert fix in str(exc.value.hint)
    assert SIGNING_KEY not in str(exc.value) + str(exc.value.hint)


def test_a_short_signing_key_and_a_bad_allowlist_are_configuration_errors(
    env: dict[str, str],
) -> None:
    """Scenario: OH20 Sessions end and never bypass (startup half, malformed values)."""
    short = _hosted_env(env, SOBRES_SESSION_SIGNING_KEY="short")
    with pytest.raises(ConfigurationError, match="32 characters"):
        create_app(short, config_path=Path(short["SOBRES_CONFIG_FILE"]), start_worker=False)
    for bad, message in (("nobody", "not an email address"), ("a@b.co:root", "unknown role")):
        environ = _hosted_env(env, SOBRES_AUTH_ALLOWLIST=bad)
        with pytest.raises(ConfigurationError, match=message):
            create_app(environ, config_path=Path(environ["SOBRES_CONFIG_FILE"]), start_worker=False)


def test_doctor_reports_the_sign_in_line_with_its_fix(cli: Any, env: dict[str, str]) -> None:
    """Scenario: OH20 Sessions end and never bypass (doctor half)."""
    local = cli("doctor", "--offline", "--format", "json")
    checks = {c["name"]: c for c in json.loads(local.stdout)["checks"]}
    assert checks["auth"]["status"] == "ok" and checks["auth"]["message"].startswith("token:")
    broken = cli(
        "doctor",
        "--offline",
        "--format",
        "json",
        env_extra={"SOBRES_AUTH_BACKEND": "firebase", "SOBRES_AUTH_ALLOWLIST": ""},
    )
    checks = {c["name"]: c for c in json.loads(broken.stdout)["checks"]}
    assert checks["auth"]["status"] == "fail"
    assert "sobres config set auth_allowlist" in checks["auth"]["fix_hint"]
    whole = cli(
        "doctor",
        "--offline",
        "--format",
        "json",
        env_extra={k: v for k, v in _hosted_env({}).items() if k.startswith("SOBRES_")},
    )
    checks = {c["name"]: c for c in json.loads(whole.stdout)["checks"]}
    assert checks["auth"]["status"] == "ok"
    assert "2 allowlisted (1 owner)" in checks["auth"]["message"]
    assert SIGNING_KEY not in whole.stdout


# ------------------------------------------------------------- the codec and allowlist
def test_allowlist_parsing_is_case_insensitive_with_viewer_as_the_default() -> None:
    allowlist = ident.Allowlist.parse(ALLOWLIST)
    assert allowlist.role_for("OWNER@example.com") == "owner"
    assert allowlist.role_for("viewer@example.com") == "viewer"
    assert allowlist.role_for("nobody@example.com") is None
    assert len(allowlist) == 2 and allowlist.owners == 1
    assert len(ident.Allowlist.parse(None)) == 0 and len(ident.Allowlist.parse(" , ")) == 0


def test_session_codec_round_trips_and_binds_the_csrf_token() -> None:
    codec = ident.SessionCodec(SIGNING_KEY)
    who = ident.Identity("sub-1", "Viewer@Example.com", True, "emailLink")
    token, session = codec.issue(who, "viewer", now=1_000)
    decoded = codec.decode(token, now=1_500)
    assert decoded == session and decoded.email == "viewer@example.com"
    assert ident.csrf_matches(session, session.csrf) and not ident.csrf_matches(session, "nope")
    assert codec.decode(token, now=1_000 + ident.SESSION_TTL_S) is None  # expiry is exact
    assert codec.decode(token + "x", now=1_500) is None
    assert codec.decode("", now=1_500) is None and codec.decode(None, now=1_500) is None
    assert ident.SessionCodec(OTHER_KEY).decode(token, now=1_500) is None
    with pytest.raises(ConfigurationError):
        ident.SessionCodec("short")


# -------------------------------------------------------------- the Firebase adapter
def _claims(**overrides: Any) -> dict[str, Any]:
    now = 1_700_000_000
    base: dict[str, Any] = {
        "iss": issuer_for(PROJECT),
        "aud": PROJECT,
        "sub": "firebase-uid-1",
        "email": "owner@example.com",
        "email_verified": True,
        "auth_time": now - 30,
        "firebase": {"sign_in_provider": "google.com"},
    }
    return {**base, **overrides}


def test_the_firebase_adapter_adds_issuer_freshness_and_subject_rules() -> None:
    """Scenario: OH18 Managed sign-in exchanged for a server session (adapter rules)."""
    now = 1_700_000_000
    seen: list[str] = []

    def verify(token: str) -> dict[str, Any]:
        seen.append(token)
        if token == "expired":
            raise ValueError("Token expired")
        return _claims(**json.loads(token)) if token.startswith("{") else _claims()

    adapter = FirebaseIdentityVerifier(PROJECT, verify=verify, clock=lambda: now)
    who = adapter.verify("good")
    assert who == ident.Identity("firebase-uid-1", "owner@example.com", True, "google.com")
    assert seen == ["good"]
    with pytest.raises(ident.IdentityError, match="rejected"):
        adapter.verify("expired")
    with pytest.raises(ident.IdentityError, match="another project"):
        adapter.verify(json.dumps({"iss": issuer_for("someone-else")}))
    with pytest.raises(ident.IdentityError, match="audience"):
        adapter.verify(json.dumps({"aud": "someone-else"}))
    with pytest.raises(ident.IdentityError, match="no subject"):
        adapter.verify(json.dumps({"sub": ""}))
    with pytest.raises(ident.IdentityError, match="recent sign-in"):
        adapter.verify(json.dumps({"auth_time": now - MAX_AUTH_AGE_S - 1}))
    with pytest.raises(ident.IdentityError, match="recent sign-in"):
        adapter.verify(json.dumps({"auth_time": None}))
    with pytest.raises(ident.IdentityError, match="no identity token"):
        adapter.verify("")
    unverified = adapter.verify(json.dumps({"email_verified": False, "firebase": {}}))
    assert unverified.email_verified is False and unverified.provider == "unknown"


def test_a_generated_signing_key_satisfies_the_codec() -> None:
    """The `obtain` hint's recipe produces a key the codec accepts."""
    ident.SessionCodec(secrets.token_urlsafe(32))
