"""Recoverable Markdown/SQL exports of user-authored backtest records."""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from sobres.data.storage.base import BacktestRepository, BacktestRunRecord


def _cell(value: Any) -> str:
    if isinstance(value, dict | list | tuple):
        value = json.dumps(value, sort_keys=True, default=str)
    return str(value if value is not None else "n/a").replace("|", "&#124;").replace("\n", "<br>")


def _table(rows: Sequence[Mapping[str, Any]]) -> str:
    if not rows:
        return "No rows.\n"
    columns = sorted(rows[0])
    lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    lines += ["| " + " | ".join(_cell(row.get(k)) for k in columns) + " |" for row in rows]
    return "\n".join(lines) + "\n"


def _atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temp.write_text(text, encoding="utf-8")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def write_bundle(folder: Path, run: BacktestRunRecord, store: BacktestRepository) -> None:
    revisions = run.summary["report_revisions"]
    for revision in revisions:
        _atomic(folder / f"report-r{revision['number']:03d}.md", revision["text"])
    _atomic(
        folder / "sample.md",
        "# Candidate sampling frame\n\n"
        "Inclusion is decided before quotes; exclusions are never replaced. Historical "
        "representativeness is unavailable for a current-membership retrospective frame.\n\n"
        + _table(run.summary.get("sample_rows", [])),
    )
    trials = store.trials(run.id)
    _atomic(
        folder / "trials.md",
        "# All trial attempts and cost sensitivities\n\n"
        + _table(
            [
                {
                    "trial": t.number,
                    "split": t.split,
                    "state": t.state,
                    "parameters": dict(t.params),
                    "events": t.n_events,
                    **t.values,
                }
                for t in trials
            ]
        ),
    )
    trade_links = []
    for t in trials:
        rows = [asdict(r) for r in store.trades(t.id)]
        for offset in range(0, len(rows), 500):
            name = f"trades/{t.split}-{t.number:04d}-{offset // 500 + 1:04d}.md"
            _atomic(
                folder / name,
                f"# Trades: {t.split}, trial {t.number}, part {offset // 500 + 1}\n\n"
                + _table(rows[offset : offset + 500]),
            )
            trade_links.append(f"- [{name}]({name})")
    # SQLite CLI .parameter uses bound values; queries remain SELECT-only.
    sql = (
        "-- Open the database read-only: sqlite3 -readonly <database>\n"
        ".parameter init\n" + f".parameter set :run_id '{run.id}'\n"
        ".parameter set :trial_number 0\n"
        "SELECT id, status, data_fingerprint, summary FROM backtest_run WHERE id=:run_id;\n"
        "SELECT number, split, state, params AS params_json, metrics FROM backtest_trial "
        "WHERE run_id=:run_id ORDER BY split, number;\n"
        "SELECT t.* FROM backtest_trade AS t JOIN backtest_trial AS p ON p.id=t.trial_id "
        "WHERE p.run_id=:run_id AND p.number=:trial_number ORDER BY t.event_id, t.leg;\n"
    )
    _atomic(folder / "queries.sql", sql)
    links = [f"- [Report revision {r['number']}](report-r{r['number']:03d}.md)" for r in revisions]
    _atomic(
        folder / "README.md",
        f"# Backtest {run.id}\n\nStatus: **{run.status}**\n\n"
        f"Analysis SHA256: `{run.summary.get('analysis_sha256', 'legacy')}`\n\n"
        + "\n".join(links)
        + "\n- [Sample](sample.md)\n- [Trials](trials.md)\n"
        "- [Read-only SQL](queries.sql)\n\n" + "\n".join(trade_links) + "\n",
    )
    bundles = sorted(
        p for p in folder.parent.iterdir() if p.is_dir() and (p / "README.md").exists()
    )
    index_path = folder.parent / "README.md"
    start, end = "<!-- backtest-runs:start -->", "<!-- backtest-runs:end -->"
    text = index_path.read_text(encoding="utf-8") if index_path.exists() else "# Backtest reports\n"
    if start in text and end in text:
        before, rest = text.split(start, 1)
        _, after = rest.split(end, 1)
    else:
        before, after = text.rstrip() + "\n\n", "\n"
    index_links = "\n".join(f"- [{p.name}]({p.name}/README.md)" for p in bundles)
    _atomic(index_path, before + start + "\n" + index_links + "\n" + end + after)
