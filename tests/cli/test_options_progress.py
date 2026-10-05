"""Interactive options runs note progress on stderr at about every 10% (#177)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

from sobres.cli.commands.options import _progress


def _run(interactive: bool, total: int) -> SimpleNamespace:
    ctx = SimpleNamespace(interactive=interactive, report_progress=Mock(), note=Mock())
    report = _progress(ctx)  # type: ignore[arg-type]
    for done in range(1, total + 1):
        report(done / total, f"collected E{done}")
    return ctx


def test_an_interactive_run_notes_the_first_step_and_each_tenth() -> None:
    ctx = _run(interactive=True, total=72)
    notes = [c.args[0] for c in ctx.note.call_args_list]
    assert notes[0] == "options: 1% (collected E1)"
    assert notes[-1] == "options: 100% (collected E72)"
    assert len(notes) == 11  # the first step, then 10%, 20%, ... 100%
    assert ctx.report_progress.call_count == 72


def test_a_short_run_notes_every_step_once() -> None:
    ctx = _run(interactive=True, total=3)
    assert ctx.note.call_count == 3


def test_a_non_interactive_run_only_reports_to_the_log() -> None:
    ctx = _run(interactive=False, total=72)
    ctx.note.assert_not_called()
    assert ctx.report_progress.call_count == 72
