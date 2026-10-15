"""The shared options and earnings conformance suite: what "a supported vendor" means.

Parametrized over adapters in ``test_options_providers.py``. Every adapter serves
the reference chain (``XYZ`` on 2026-10-20) from recorded fixtures with the
network blocked, and the suite checks it in the owned vocabulary only, so a new
vendor is one more entry there.

Scenarios: OD9 Provider individuality stays in its adapter; OD3 Imported data
and provider failure; OD12 EOD quotes by aggregation are labelled and budgeted.
"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from sobres.core.options.models import EarningsEventVersion, OptionContract, OptionQuote
from sobres.data.options.base import (
    EOD_QUOTE_MODES,
    CapabilityUnavailableError,
    EarningsCalendarSource,
    OptionsDataSource,
    RequestBudget,
)

UNDERLYING = "XYZ"
AS_OF = date(2026, 10, 20)
NOON = datetime(2026, 10, 20, 12, 0, tzinfo=ZoneInfo("America/New_York"))


class OptionsConformance:
    """Each method returns owned types with the same semantics on every adapter."""

    def test_mx17_nbbo_then_last_then_nothing(self, options_source: OptionsDataSource) -> None:
        """Scenario: MX17 NBBO, then last trade, then nothing (0031).

        On every adapter's synthetic chain: the 105 call has NBBO quotes at 11:52 and 12:03
        and a trade at 11:58, the 95 put only a trade at 11:20, the 110 call neither.
        """
        if not options_source.capabilities.supports("intraday"):
            with pytest.raises(CapabilityUnavailableError):
                options_source.quote_at(self._ids(options_source), NOON, RequestBudget())
            return
        call, put, far = self._ids(options_source)
        batch = options_source.quote_at([call, put, far], NOON, RequestBudget())
        by_id = {o.quote.contract_id: o for o in batch.observations}
        assert set(by_id) == {call, put}
        nbbo = by_id[call]
        assert nbbo.source == "nbbo" and (nbbo.quote.bid, nbbo.quote.ask) == (1.00, 1.04)
        assert nbbo.quote.quoted_at == datetime(2026, 10, 20, 11, 52, tzinfo=NOON.tzinfo)
        last = by_id[put]
        assert last.source == "last_trade" and last.quote.bid == last.quote.ask == 2.30
        assert last.quote.quoted_at == datetime(2026, 10, 20, 11, 20, tzinfo=NOON.tzinfo)

    def _ids(self, source: OptionsDataSource) -> list[str]:
        return [c.vendor_id for c in source.contracts(UNDERLYING, AS_OF)]

    def test_capabilities_are_declared(self, options_source: OptionsDataSource) -> None:
        caps = options_source.capabilities
        assert caps.name == options_source.name
        assert caps.eod_quotes in EOD_QUOTE_MODES

    def test_contracts_are_owned_models(self, options_source: OptionsDataSource) -> None:
        found = options_source.contracts(UNDERLYING, AS_OF)
        assert found and all(isinstance(c, OptionContract) for c in found)
        assert {c.underlying_id for c in found} == {UNDERLYING}
        assert len({c.vendor_id for c in found}) == len(found)

    def test_contracts_respect_expiry_and_strike_bounds(
        self, options_source: OptionsDataSource
    ) -> None:
        """0025 OB3: every bound is inclusive and narrows the chain the same on each adapter."""
        every = options_source.contracts(UNDERLYING, AS_OF)
        expiry, strike = every[0].expiry, every[0].strike
        found = options_source.contracts(
            UNDERLYING, AS_OF, expiry_from=expiry, expiry_to=expiry,
            strike_min=strike, strike_max=strike,
        )  # fmt: skip
        want = [c for c in every if c.expiry == expiry and c.strike == strike]
        assert found and [c.vendor_id for c in found] == [c.vendor_id for c in want]
        assert options_source.contracts(UNDERLYING, AS_OF, strike_min=10_000.0) == []

    def test_quotes_carry_provenance_and_repeat_identically(
        self, options_source: OptionsDataSource
    ) -> None:
        ids = self._ids(options_source)
        first = options_source.eod_quotes(ids, AS_OF, RequestBudget())
        second = options_source.eod_quotes(ids, AS_OF, RequestBudget())
        assert first.complete and len(first.observations) == len(ids)
        for obs in first.observations:
            assert isinstance(obs.quote, OptionQuote) and obs.quote.quoted_at.tzinfo is not None
            assert obs.provenance.provider == options_source.name
            assert obs.provenance.entitlement and obs.provenance.content_hash
        assert [o.provenance.content_hash for o in first.observations] == [
            o.provenance.content_hash for o in second.observations
        ]
        assert [o.quote for o in first.observations] == [o.quote for o in second.observations]

    def test_aggregated_quotes_are_labelled_with_requests_spent(
        self, options_source: OptionsDataSource
    ) -> None:
        if options_source.capabilities.eod_quotes != "aggregated":
            pytest.skip("adapter supplies native end-of-day quotes")
        ids = self._ids(options_source)
        batch = options_source.eod_quotes(ids, AS_OF, RequestBudget())
        assert all(o.requests_spent > 0 for o in batch.observations)
        assert batch.requests_spent == sum(o.requests_spent for o in batch.observations)

    def test_exhausted_budget_stops_at_a_checkpoint_never_silently(
        self, options_source: OptionsDataSource
    ) -> None:
        ids = self._ids(options_source)
        unbounded = options_source.eod_quotes(ids, AS_OF, RequestBudget())
        if unbounded.requests_spent == 0:
            pytest.skip("adapter reads bulk files and spends no requests")
        per_contract = unbounded.requests_spent // len(ids)
        budget = RequestBudget(limit=per_contract)
        batch = options_source.eod_quotes(ids, AS_OF, budget)
        assert not batch.complete and batch.checkpoint is not None
        assert len(batch.observations) == 1 and budget.spent <= per_contract
        assert list(batch.checkpoint.covered) + list(batch.checkpoint.remaining) == ids
        assert "budget" in batch.checkpoint.reason

    def test_an_unavailable_input_is_declared_and_refused(
        self, options_source: OptionsDataSource
    ) -> None:
        caps = options_source.capabilities
        ids = self._ids(options_source)
        if caps.supports("open_interest"):
            assert set(options_source.open_interest(ids, AS_OF)) == set(ids)
        else:
            assert "open_interest" in caps.unavailable
            with pytest.raises(CapabilityUnavailableError):
                options_source.open_interest(ids, AS_OF)


class EarningsConformance:
    def test_events_keep_every_revision_with_availability(
        self, earnings_source: EarningsCalendarSource
    ) -> None:
        caps = earnings_source.capabilities
        assert caps.name == earnings_source.name
        events = earnings_source.events(date(2026, 10, 1), date(2026, 11, 30))
        assert events and all(isinstance(e, EarningsEventVersion) for e in events)
        assert all(e.available_at.tzinfo is not None for e in events)
        if caps.revisions:
            versions = sorted(
                e.version for e in events if e.fiscal_quarter == events[0].fiscal_quarter
            )
            assert versions == list(range(1, len(versions) + 1)) and len(versions) > 1


class EarningsTickerFilterConformance:
    """0023 EC1: ``tickers`` narrows the result and never drops a version."""

    def test_events_filtered_by_tickers_keep_every_version(
        self, earnings_source: EarningsCalendarSource
    ) -> None:
        start, end = date(2026, 10, 1), date(2026, 11, 30)
        everything = earnings_source.events(start, end)
        assert everything
        target = everything[0].security_id
        filtered = earnings_source.events(start, end, tickers=[target])
        assert filtered == [e for e in everything if e.security_id == target]
        assert earnings_source.events(start, end, tickers=["NOSUCH"]) == []
        assert earnings_source.events(start, end, tickers=[]) == []
