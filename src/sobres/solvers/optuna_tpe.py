"""Optuna TPE search behind the harness's ``Optimizer`` protocol (0030 design 8).

The only file that imports optuna; no optuna type appears in a signature. TPE (Bergstra
et al. 2011) is reproducible with a fixed seed only when trials run one at a time in one
process, so the study is in-memory and sequential. The harness's own tables are the record;
Optuna's storage is never used. Trial 0 is the as-is parameter set (``enqueue_trial``).
Install with ``pip install "sobres[backtest]"``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sobres.core.backtest_lab.params import Params, ParamSpec
from sobres.core.errors import ConfigurationError

INSTALL_HINT = 'pip install "sobres[backtest]"'


def available() -> bool:
    try:
        import optuna  # noqa: F401
    except ImportError:
        return False
    return True


class OptunaTPE:
    name = "optuna-tpe"

    def __init__(self, params: Sequence[ParamSpec], as_is: Params, seed: int) -> None:
        try:
            import optuna
        except ImportError as exc:
            raise ConfigurationError(
                "--optimizer optuna needs the optuna package", hint=INSTALL_HINT
            ) from exc
        optuna.logging.set_verbosity(optuna.logging.WARNING)
        self._optuna: Any = optuna
        self._params = tuple(params)
        sampler = optuna.samplers.TPESampler(
            seed=seed, n_startup_trials=20, multivariate=False, group=False
        )
        self._study: Any = optuna.create_study(
            direction="maximize", sampler=sampler, pruner=optuna.pruners.NopPruner()
        )
        self._study.enqueue_trial(dict(as_is))
        self._open: dict[str, Any] = {}

    def _suggest(self, trial: Any, p: ParamSpec) -> Any:
        if p.kind == "categorical":
            choices = [str(c) for c in p.choices]
            picked = trial.suggest_categorical(p.name, choices)
            return next(c for c in p.choices if str(c) == picked)
        assert p.low is not None and p.high is not None
        if p.kind == "int":
            return trial.suggest_int(p.name, int(p.low), int(p.high), step=int(p.step or 1))
        return trial.suggest_float(p.name, p.low, p.high, step=p.step)

    def ask(self) -> Params | None:
        trial = self._study.ask()
        params = {p.name: self._suggest(trial, p) for p in self._params}
        self._open[_key(params)] = trial
        return params

    def tell(self, params: Params, objective: float | None) -> None:
        trial = self._open.pop(_key(params), None)
        if trial is None:
            return
        if objective is None:
            self._study.tell(trial, state=self._optuna.trial.TrialState.FAIL)
        else:
            self._study.tell(trial, objective)


def _key(params: Params) -> str:
    return "|".join(f"{k}={params[k]}" for k in sorted(params))
