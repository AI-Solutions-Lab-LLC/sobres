"""Markdown report for one backtest run (0030 design 9).

Fixed section order. Every number carries its sample size. Pure string assembly over the
run result and its header facts, so the same stored rows give the same bytes.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from sobres.core.backtest_lab import max_itm_call
from sobres.core.backtest_lab.harness import RunResult, Trial, Verdict
from sobres.core.backtest_lab.power import power_report
from sobres.core.backtest_lab.stats import Summary, segment
from sobres.core.backtest_lab.trades import EventOutcome

DISCLAIMER = (
    "Research only, not investment advice. Simulated fills at end-of-day quotes; past "
    "results do not predict future ones."
)


@dataclass(frozen=True)
class Header:
    run_id: str
    created: str
    window: tuple[str, str]
    universe: str
    data_flags: Sequence[str]
    data_fingerprint: str
    sobres_version: str
    git_sha: str
    requests: int | None = None
    notes: Sequence[str] = field(default_factory=tuple)
    headline: Sequence[str] = field(default_factory=tuple)
    """Statements the first section opens with: the universe's bias, the price basis."""


def _pct(x: float | None, digits: int = 1) -> str:
    return "n/a" if x is None else f"{x * 100:+.{digits}f}%"


def _share(x: float | None, digits: int = 1) -> str:
    return "n/a" if x is None else f"{x * 100:.{digits}f}%"


def _num(x: float | None, digits: int = 3) -> str:
    return "n/a" if x is None else f"{x:.{digits}f}"


def _usd(x: float | None) -> str:
    return "n/a" if x is None else f"${x:,.2f}"


def summary_table(s: Summary, title: str) -> list[str]:
    q = s.quantiles
    qs = ("p05", "p25", "p50", "p75", "p95")
    rows = [
        ("Inference", s.inference_note),
        ("Portfolio metrics", s.portfolio_note),
        (
            "Unweighted mean / weight effective n",
            f"{_pct(s.unweighted_mean)} / {_num(s.weight_effective_n, 1)}",
        ),
        (
            "Events / resolved / unresolved / excluded",
            f"{s.n_events} / {s.n_resolved} / {s.n_unresolved} / {s.n_excluded}",
        ),
        ("Trades (legs) resolved", str(s.n_trades)),
        ("Weighted mean return on debit (n = resolved)", _pct(s.mean)),
        ("Exploratory 95% CI (whole quarters, block=2)", f"{_pct(s.ci_low)} to {_pct(s.ci_high)}"),
        ("One-sided p, H0: mean <= 0", _num(s.p_value, 4)),
        ("t-statistic (unavailable: dependent event sample)", _num(s.t_stat, 2)),
        ("Standard deviation", _share(s.sd)),
        (
            "p5 / p25 / p50 / p75 / p95",
            " / ".join(_pct(q.get(k)) for k in ("p05", "p25", "p50", "p75", "p95")),
        ),
        (
            "Unweighted win rate (iid Wilson 95%, descriptive)",
            f"{_share(s.win_rate)} ({_share(s.win_low)} to {_share(s.win_high)})",
        ),
        (
            "Expected profit per event (1 contract per leg)",
            f"{_usd(s.mean_pnl)} (sd {_usd(s.sd_pnl)})",
        ),
        ("Profit per $1,000 of debit", _usd(s.pnl_per_1000_debit)),
        ("Sum of individual trade P&L (not an account return)", _usd(s.total_pnl)),
        ("Profit factor", _num(s.profit_factor, 2)),
        ("CVaR 5% (mean of worst 5% of events)", _pct(s.cvar05)),
        ("Worst / best event", f"{_pct(s.worst)} / {_pct(s.best)}"),
        ("Seasons / mean P&L per season", f"{s.season_count} / {_usd(s.season_mean_pnl)}"),
        (
            "Sharpe per season (annualized)",
            f"{_num(s.sharpe_season, 2)} ({_num(s.sharpe_annual, 2)})",
        ),
        ("Sortino per season", _num(s.sortino_season, 2)),
        ("Funded portfolio max drawdown (unavailable)", _usd(s.max_drawdown)),
        ("Worst season P&L", _usd(s.worst_season_pnl)),
        (
            "One-year P&L, p5 / p25 / p50 / p75 / p95 (4 seasons resampled)",
            " / ".join(_usd(s.annual_pnl_quantiles.get(k)) for k in qs),
        ),
        ("Mean if every unresolved event lost its whole debit", _pct(s.unresolved_full_loss_mean)),
    ]
    out = [f"### {title}", "", "| Measure | Value |", "|---|---|"]
    out += [f"| {a} | {b} |" for a, b in rows]
    return [*out, ""]


def _params_table(trials: Sequence[Trial], names: Sequence[str], limit: int) -> list[str]:
    head = ["#", "state", *names, "n", "mean", "p25", "p50", "p75", "p95", "objective"]
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    ranked = sorted(trials, key=lambda t: (t.objective is None, -(t.objective or 0), t.number))
    for t in ranked[:limit]:
        s = t.summary
        cells = [
            str(t.number),
            t.state,
            *(str(t.params[n]) for n in names),
            str(s.n_resolved),
            _pct(s.mean),
            *(_pct(s.quantiles.get(k)) for k in ("p25", "p50", "p75", "p95")),
            _num(t.objective, 4),
        ]
        out.append("| " + " | ".join(cells) + " |")
    return out


def _segments(outcomes: Sequence[EventOutcome], key: str, title: str) -> list[str]:
    rows = segment(outcomes, key)
    if not rows:
        return []
    out = [f"#### {title}", "", "| Group | n | Mean | Median |", "|---|---|---|---|"]
    out += [
        f"| {g} | {int(v['n'])} | {_pct(v['mean'])} | {_pct(v['median'])} |"
        for g, v in rows.items()
    ]
    return [*out, ""]


def sized_section(outcomes: Sequence[EventOutcome]) -> list[str]:
    """Dollar results of trades sized to at least $1,000 of premium (0031 MX19)."""
    s = max_itm_call.sized_trades(outcomes)
    lines = [
        "#### Sized trades: at least $1,000 of premium each, commissions on top",
        "",
        "Trades are unequal (one contract may cost up to almost $2,000), so the dollar results "
        "and the premium-weighted return sit beside the per-trade statistics.",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| Trades | {len(s.trades)} |",
        f"| Total premium | {_usd(s.total_premium)} |",
        f"| Total P&L | {_usd(s.total_pnl)} |",
        f"| Premium-weighted return (total P&L / total premium) | "
        f"{_pct(s.premium_weighted_return)} |",
        f"| Peak open trades | {s.peak_open_trades} |",
        f"| Peak premium deployed | {_usd(s.peak_premium)} |",
        "",
    ]
    if s.trades:
        lines += [
            "| Event | Entry | Exit | Contracts | Premium | P&L | Return on premium |",
            "|---|---|---|---|---|---|---|",
        ]
        lines += [
            f"| {t.event_id} | {t.entry_date} | {t.exit_date} | {t.contracts} | "
            f"{_usd(t.premium)} | {_usd(t.pnl)} | {_pct(t.return_on_premium)} |"
            for t in s.trades
        ]
        lines.append("")
    return lines


def target_accuracy(outcomes: Sequence[EventOutcome]) -> dict[str, float] | None:
    pairs = [
        (t.target_price, t.exit_price)
        for o in outcomes
        if o.status == "resolved"
        for t in o.trades
        if t.status == "resolved"
        and t.target_price is not None
        and t.exit_price is not None
        and t.exit_rule == "scheduled"
    ]
    if not pairs:
        return None
    errors = [exit_ - target for target, exit_ in pairs]
    return {
        "n": float(len(pairs)),
        "bias": sum(errors) / len(errors),
        "mae": sum(abs(e) for e in errors) / len(errors),
        "share_beat": sum(1 for e in errors if e >= 0) / len(errors),
    }


def build(
    result: RunResult,
    header: Header,
    verdict: Verdict,
    *,
    holdout: tuple[Trial, Summary] | None = None,
    leakage: Sequence[tuple[str, str, str]] = (),
) -> str:
    d = result.definition
    names = [p.name for p in d.params]
    lines: list[str] = [
        f"# Backtest: {d.name} v{d.version}",
        "",
        f"{d.title}",
        "",
        "## 1. Run",
        "",
        *(line for h in header.headline for line in (f"> **{h}**", "")),
        "| Field | Value |",
        "|---|---|",
        f"| Run id | `{header.run_id}` |",
        f"| Created (UTC) | {header.created} |",
        f"| Strategy file sha256 | `{d.spec_sha256}` |",
        f"| Window (release dates) | {header.window[0]} to {header.window[1]} |",
        f"| Selection seasons | {', '.join(result.split.selection_seasons)} |",
        f"| Held-out seasons | {', '.join(result.split.holdout_seasons) or 'none'} |",
        f"| Purged by the {21}-day embargo | {len(result.split.purged)} events |",
        f"| Universe | {header.universe} |",
        f"| Data flags | {', '.join(header.data_flags) or 'none'} |",
        f"| Data fingerprint | `{header.data_fingerprint}` |",
        f"| Optimizer / trials / objective | {result.optimizer} / {len(result.trials)} / "
        f"{result.objective} |",
        f"| Seed | {result.seed} |",
        f"| sobres / git | {header.sobres_version} / `{header.git_sha}` |",
    ]
    if header.requests is not None:
        lines.append(f"| Provider requests this run | {header.requests:,} |")
    lines += ["", "## 2. Verdict", "", f"**{verdict.label}**", ""]
    lines += [f"- {f}" for f in verdict.failing] or ["- every condition of design 7 holds"]
    lines += ["", "## 3. Strategy and as-is parameters", "", d.description, ""]
    lines += ["| # | Parameter | As-is | Search space | Meaning |", "|---|---|---|---|---|"]
    for i, p in enumerate(d.params, 1):
        space = ", ".join(map(str, p.grid()))
        lines.append(f"| {i} | `{p.name}` | {p.default} | {space} | {p.description} |")
    base = result.baseline.summary
    lines += ["", "## 4. Sample", ""]
    lines += [f"- `{k}`: {v}" for k, v in base.exclusions.items()] or ["- nothing excluded"]
    lines += ["", "## 5. Baseline: the strategy as it runs today", ""]
    lines += summary_table(base, "As-is parameters, selection seasons")
    lines += _segments(result.baseline.outcomes, "season", "By season")
    lines += _segments(result.baseline.outcomes, "leg", "By leg")
    lines += _segments(result.baseline.outcomes, "sector", "By sector")
    if d.kind == max_itm_call.NAME:
        lines += sized_section(result.baseline.outcomes)
    acc = target_accuracy(result.baseline.outcomes)
    if acc is not None:
        lines += [
            "#### Black-Scholes target price (0028) against the realized exit",
            "",
            f"n = {int(acc['n'])} scheduled exits; bias (exit minus target) "
            f"{_usd(acc['bias'])}; mean absolute error {_usd(acc['mae'])}; exit at or "
            f"above target {_share(acc['share_beat'])}.",
            "",
        ]
    pw = result.power
    lines += ["## 6. Sample size and power", ""]
    if pw is None:
        lines += ["Too few resolved events to estimate sigma.", ""]
    else:
        lines += [
            f"From the baseline: sigma {_share(pw.sigma)}, {pw.events_per_season:.0f} events per "
            f"season, intraclass correlation {pw.rho:.4f}, design effect {pw.design_effect:.2f}. "
            f"Resolved n = {pw.n}, effective n = {pw.n_eff:.0f}. Minimum detectable edge at "
            f"alpha {pw.alpha} one-sided, power {pw.power:.0%}: {_share(pw.mde)}.",
            "",
            "| Edge to detect | Events needed (iid) | Events needed (with design effect) | Have |",
            "|---|---|---|---|",
        ]
        lines += [
            f"| {_pct(r.delta, 0)} | {r.n_iid:,} | {r.n_required:,} | {pw.n:,} |" for r in pw.rows
        ]
        lines += [
            "",
            "underpowered at a 5% edge" if pw.underpowered() else "enough events for a 5% edge",
            "",
        ]
    if pw is not None:
        lines += [
            "Planning sensitivity (unequal-cluster m* = sum(n_q²)/N; fitted ICC is unstable "
            "with few quarters). These event-count approximations do not make a two-quarter "
            "holdout adequately powered.",
            "",
            "| Assumed ICC | Design effect | Events for 5% edge |",
            "|---|---|---|",
        ]
        for rho in (0.0, 0.005, 0.01, 0.02):
            sensitivity = power_report(pw.sigma, rho, pw.events_per_season, pw.n)
            lines.append(
                f"| {rho} | {sensitivity.design_effect:.2f} | {sensitivity.required(0.05)} |"
            )
        lines.append("")
    lines += ["## 7. Search", ""]
    if len(result.trials) <= 1:
        lines += ["Baseline only (`--optimizer none`).", ""]
    else:
        lines += [
            f"{len(result.trials)} trials, ranked by `{result.objective}`. Top 10, every "
            "cost assumption shown for sensitivity:",
            "",
        ]
        lines += _params_table(result.trials, names, 10)
        if result.best is not None:
            lines += [
                "",
                f"Best trial: #{result.best.number}, parameters "
                + ", ".join(f"`{k}={v}`" for k, v in result.best.params.items()),
                "",
            ]
            lines += summary_table(result.best.summary, f"Best trial #{result.best.number}")
    of = result.overfit
    lines += ["## 8. Overfitting diagnostics", ""]
    if of is None:
        lines += [
            (
                "Unavailable: aligned funded portfolio returns are not stored. Event "
                "rows cannot supply confirmatory RC, DSR or PBO. Adaptive searches "
                "remain descriptive."
            ),
            "",
        ]
    else:
        lines += [
            "| Measure | Value | Pass if |",
            "|---|---|---|",
            f"| Reality-check p over {of.trials} trials at the honest cost | "
            f"{_num(of.reality_check_p, 4)} | < 0.05 |",
            f"| Deflated Sharpe ratio | {_num(of.dsr, 3)} (SR {_num(of.sr_best, 4)}, "
            f"SR0 {_num(of.sr0, 4)}) | > 0.95 |",
            f"| Probability of backtest overfitting ({of.cscv_combinations} CSCV splits) | "
            f"{_num(of.pbo, 3)} | < 0.5 |",
            "",
        ]
    lines += ["## 9. Held-out seasons", ""]
    if holdout is None:
        lines += ["Not opened. Run `sobres backtest holdout <run>` once to open them.", ""]
    else:
        trial, s = holdout
        lines += summary_table(s, f"Trial #{trial.number} on the held-out seasons")
    lines += ["## 10. Leakage controls", "", "| Control | Status | Proof |", "|---|---|---|"]
    lines += [f"| {a} | {b} | {c} |" for a, b, c in leakage]
    lines += ["", "## 11. Data caveats", ""]
    lines += [f"- {n}" for n in header.notes]
    lines += ["", "---", "", DISCLAIMER, ""]
    return "\n".join(lines)


def describe_params(params: Mapping[str, Any]) -> str:
    return ", ".join(f"{k}={v}" for k, v in params.items())
