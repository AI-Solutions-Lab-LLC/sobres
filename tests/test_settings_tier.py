"""Settings tiers.

Scenario: One essential setting (0014) is superseded by Scenario: The user-supplied keys
are essential (0020): trading and the Massive key joined the FRED key in the default walk.
"""

from __future__ import annotations

from sobres.settings import all_settings

ESSENTIAL = [
    "fred_api_key",
    "alpaca_key_id",
    "alpaca_secret_key",
    "alpaca_environment",
    "massive_api_key",
]


def test_essential_settings_are_the_user_supplied_keys() -> None:
    """Scenario: The user-supplied keys are essential."""
    assert [s.key for s in all_settings() if not s.advanced] == ESSENTIAL
    for setting in all_settings():
        if setting.key in ESSENTIAL and setting.secret:
            assert setting.pitch, setting.key
            assert setting.obtain and "https://" in setting.obtain, setting.key
    # Addressing a live brokerage account stays a deliberate, advanced step.
    assert next(s for s in all_settings() if s.key == "trading_live_enabled").advanced
