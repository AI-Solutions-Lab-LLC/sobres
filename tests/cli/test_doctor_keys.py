"""``sobres doctor`` collects missing API keys, and verifies the Alpaca pair (0020).

Scenarios: Doctor prompts for missing keys in a terminal; Doctor never prompts for
machine output; Doctor verifies the Alpaca pair.
"""

from __future__ import annotations

import io
from collections.abc import Callable
from typing import Any

import pytest

from sobres.cli.commands.doctor import DoctorParams, doctor
from sobres.cli.context import Context
from sobres.config import read_config_file
from sobres.doctor import check_for, set_hint
from sobres.settings import LiveResult, get_setting

TYPED = "SENTINEL-doctor-key-0020"


def _terminal(
    make_context: Callable[..., Context],
    answers: dict[str, str],
    confirms: dict[str, bool],
    **kw: Any,
) -> tuple[Context, list[tuple[str, bool]], io.StringIO]:
    asked: list[tuple[str, bool]] = []

    def prompt(question: str, secret: bool) -> str:
        asked.append((question, secret))
        return next((v for k, v in answers.items() if k in question), "")

    def confirm(question: str) -> bool:
        return next((v for k, v in confirms.items() if k in question), False)

    ctx = make_context(prompt=prompt, confirm=confirm, **kw)
    ctx.interactive = True
    err = io.StringIO()
    ctx.stderr = err
    return ctx, asked, err


def test_doctor_prompts_for_missing_keys_in_a_terminal(
    make_context: Callable[..., Context],
) -> None:
    """Scenario: Doctor prompts for missing keys in a terminal."""
    ctx, asked, err = _terminal(make_context, {"fred_api_key": TYPED}, {"Enter them now": True})
    report = doctor(DoctorParams(offline=True), ctx)
    names = [q.strip().split(" ")[0] for q, _ in asked]
    assert names == ["fred_api_key", "alpaca_key_id", "alpaca_secret_key", "massive_api_key"]
    assert all(secret for _, secret in asked)  # every key typed with hidden input
    assert read_config_file(ctx.config.path)["fred_api_key"] == TYPED
    checks = {c["name"]: c for c in report.checks}
    assert checks["setting:fred_api_key"]["message"] == "fred_api_key: present (from file)"
    assert "saved fred_api_key" in err.getvalue() and "mode 0600" in err.getvalue()
    assert TYPED not in err.getvalue() + report.model_dump_json()


def test_declining_the_offer_changes_nothing(make_context: Callable[..., Context]) -> None:
    ctx, asked, err = _terminal(make_context, {"fred_api_key": TYPED}, {"Enter them now": False})
    doctor(DoctorParams(offline=True), ctx)
    assert asked == [] and not ctx.config.path.exists()
    assert "later: sobres doctor --keys" in err.getvalue()


def test_keys_flag_walks_every_key_even_when_set(make_context: Callable[..., Context]) -> None:
    from sobres.config import write_config_file

    ctx, asked, _ = _terminal(make_context, {}, {})
    write_config_file(ctx.config.path, {"fred_api_key": "OLD"})
    ctx, asked, _ = _terminal(make_context, {}, {})
    doctor(DoctorParams(offline=True, keys=True), ctx)
    # fred is set, so it is offered for replacement rather than prompted; the rest are asked.
    assert [q.strip().split(" ")[0] for q, _ in asked] == [
        "alpaca_key_id",
        "alpaca_secret_key",
        "massive_api_key",
    ]
    assert read_config_file(ctx.config.path)["fred_api_key"] == "OLD"


@pytest.mark.parametrize(
    ("params", "change"),
    [
        (DoctorParams(offline=True), {"fmt": "json"}),
        (DoctorParams(offline=True), {"fmt": "csv"}),
        (DoctorParams(offline=True, prompt_keys=False), {}),
        (DoctorParams(offline=True), {"interactive": False}),
        (DoctorParams(offline=True, keys=True), {"surface": "api"}),
    ],
)
def test_doctor_never_prompts_for_machine_output(
    make_context: Callable[..., Context], params: DoctorParams, change: dict[str, Any]
) -> None:
    """Scenario: Doctor never prompts for machine output."""
    ctx, asked, _ = _terminal(make_context, {"fred_api_key": TYPED}, {"Enter them now": True})
    for key, value in change.items():
        setattr(ctx, key, value)
    doctor(params, ctx)
    assert asked == [] and not ctx.config.path.exists()


def test_doctor_verifies_the_alpaca_pair(
    make_context: Callable[..., Context], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: Doctor verifies the Alpaca pair."""
    check = check_for("setting-live:alpaca_credentials")
    assert check.network
    calls: list[tuple[str, str, str]] = []
    verdict = [LiveResult(True, "Alpaca accepted the live credentials")]

    def verify(self: Context, key_id: str, secret: str, environment: str) -> LiveResult:
        calls.append((key_id, secret, environment))
        return verdict[0]

    monkeypatch.setattr(Context, "verify_broker_credentials", verify)
    half = make_context(environ={"SOBRES_ALPACA_KEY_ID": "PK"})
    skipped = check.run(half)
    assert skipped.status == "skip" and "alpaca_secret_key not set" in skipped.message
    assert calls == []
    pair = {
        "SOBRES_ALPACA_KEY_ID": "PK",
        "SOBRES_ALPACA_SECRET_KEY": "SK",
        "SOBRES_ALPACA_ENVIRONMENT": "live",
    }
    ok = check.run(make_context(environ=pair))
    assert ok.status == "ok" and calls == [("PK", "SK", "live")]
    verdict[0] = LiveResult(False, "Alpaca rejected the credentials (HTTP 403)")
    bad = check.run(make_context(environ=pair))
    assert bad.status == "fail" and "sobres doctor --keys" in (bad.fix_hint or "")


def test_secret_fix_hints_point_at_the_hidden_prompt() -> None:
    hint = set_hint(get_setting("massive_api_key"))
    assert hint.startswith("run: sobres doctor --keys")
    assert "sobres config set massive_api_key" in hint  # the scripted route stays documented
    assert set_hint(get_setting("log_level")) == "run: sobres config set log_level <value>"
