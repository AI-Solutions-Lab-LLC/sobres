"""Strategy parameters and strategy files (0030 design 2).

A strategy declares at most ten parameters. Each has a kind, an as-is value and a
search space. A strategy file is TOML; its text and sha256 are stored with the strategy so
a result can always be traced to the exact definition that produced it.
"""

from __future__ import annotations

import hashlib
import itertools
import re
import tomllib
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from sobres.core.errors import UsageError

MAX_PARAMS = 10
NAME = re.compile(r"^[a-z][a-z0-9-]{1,62}$")
PARAM_NAME = re.compile(r"^[a-z][a-z0-9_]{0,40}$")

Value = str | int | float
Params = dict[str, Value]
Kind = Literal["int", "float", "categorical"]


@dataclass(frozen=True)
class ParamSpec:
    name: str
    kind: Kind
    default: Value
    description: str = ""
    low: float | None = None
    high: float | None = None
    step: float | None = None
    choices: tuple[Value, ...] = ()

    def __post_init__(self) -> None:
        if not PARAM_NAME.match(self.name):
            raise UsageError(f"parameter name {self.name!r} must be snake_case")
        if self.kind == "categorical":
            if not self.choices:
                raise UsageError(f"parameter {self.name}: a categorical needs choices")
            if self.default not in self.choices:
                raise UsageError(f"parameter {self.name}: as-is {self.default!r} not in choices")
        else:
            if self.low is None or self.high is None or self.high < self.low:
                raise UsageError(f"parameter {self.name}: needs low <= high")
            if not self.low <= float(self.default) <= self.high:
                raise UsageError(f"parameter {self.name}: as-is {self.default} outside its range")
            if self.kind == "int" and (self.step is None or self.step < 1):
                object.__setattr__(self, "step", 1)

    def grid(self) -> tuple[Value, ...]:
        """Every value a grid search tries, in declared order."""
        if self.kind == "categorical":
            return self.choices
        assert self.low is not None and self.high is not None
        step = self.step or (self.high - self.low) / 4 or 1.0
        n = round((self.high - self.low) / step) + 1
        values = [self.low + i * step for i in range(n)]
        if self.kind == "int":
            return tuple(round(v) for v in values)
        return tuple(round(v, 10) for v in values)

    def coerce(self, value: Value) -> Value:
        if self.kind == "categorical":
            match = next((c for c in self.choices if str(c) == str(value)), None)
            if match is None:
                raise UsageError(f"parameter {self.name}: {value!r} is not one of {self.choices}")
            return match
        number = float(value)
        assert self.low is not None and self.high is not None
        if not self.low <= number <= self.high:
            raise UsageError(f"parameter {self.name}: {value} outside [{self.low}, {self.high}]")
        return round(number) if self.kind == "int" else number


@dataclass(frozen=True)
class StrategyDefinition:
    """What ``backtest strategy add`` stores: the parsed file plus its text and hash."""

    name: str
    version: int
    kind: str
    instrument: str
    title: str
    description: str
    params: tuple[ParamSpec, ...]
    spec_text: str
    spec_sha256: str
    settings: Mapping[str, Value] = field(default_factory=dict)

    def as_is(self) -> Params:
        return {p.name: p.default for p in self.params}

    def spec(self, name: str) -> ParamSpec:
        found = next((p for p in self.params if p.name == name), None)
        if found is None:
            raise UsageError(f"strategy {self.name} has no parameter {name!r}")
        return found

    def coerce(self, params: Mapping[str, Value]) -> Params:
        unknown = set(params) - {p.name for p in self.params}
        if unknown:
            raise UsageError(f"unknown parameter(s) for {self.name}: {', '.join(sorted(unknown))}")
        merged = self.as_is() | dict(params)
        return {p.name: p.coerce(merged[p.name]) for p in self.params}

    def param_columns(self, params: Mapping[str, Value] | None = None) -> dict[str, str | None]:
        """``param_N_name`` / ``param_N_value`` pairs, N = 1..10, ``None`` past the last."""
        values = self.as_is() if params is None else dict(params)
        out: dict[str, str | None] = {}
        for i in range(MAX_PARAMS):
            spec = self.params[i] if i < len(self.params) else None
            out[f"param_{i + 1}_name"] = None if spec is None else spec.name
            out[f"param_{i + 1}_value"] = None if spec is None else str(values[spec.name])
        return out


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _spec(name: str, body: Mapping[str, object]) -> ParamSpec:
    kind = str(body.get("kind", ""))
    if kind not in ("int", "float", "categorical"):
        raise UsageError(f"parameter {name}: kind must be int, float or categorical")
    raw_choices = body.get("choices", ()) or ()
    choices: tuple[Value, ...] = tuple(raw_choices) if isinstance(raw_choices, list | tuple) else ()
    if "as_is" not in body:
        raise UsageError(f"parameter {name}: as_is (the value tested first) is required")
    default = body["as_is"]

    def num(key: str) -> float | None:
        v = body.get(key)
        return None if v is None else float(v)  # type: ignore[arg-type]

    return ParamSpec(
        name=name,
        kind=kind,  # type: ignore[arg-type]
        default=default,  # type: ignore[arg-type]
        description=str(body.get("description", "")),
        low=num("low"),
        high=num("high"),
        step=num("step"),
        choices=choices,
    )


def parse_strategy_file(text: str) -> StrategyDefinition:
    """Parse a strategy TOML document. Every problem is a usage error naming the field."""
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise UsageError(f"strategy file is not valid TOML: {exc}") from exc
    head = doc.get("strategy")
    if not isinstance(head, dict):
        raise UsageError("strategy file needs a [strategy] table")
    name = str(head.get("name", ""))
    if not NAME.match(name):
        raise UsageError(
            f"strategy name {name!r} must be lowercase letters, digits and hyphens (2-63 chars)"
        )
    for key in ("kind", "instrument", "title", "description"):
        if not str(head.get(key, "")).strip():
            raise UsageError(f"[strategy] {key} is required")
    raw = doc.get("parameters", {})
    if not isinstance(raw, dict):
        raise UsageError("[parameters] must be a table of tables")
    if len(raw) > MAX_PARAMS:
        raise UsageError(f"a strategy may declare at most {MAX_PARAMS} parameters, got {len(raw)}")
    params = tuple(_spec(n, b) for n, b in raw.items())
    settings = doc.get("settings", {})
    return StrategyDefinition(
        name=name,
        version=int(head.get("version", 1)),
        kind=str(head["kind"]),
        instrument=str(head["instrument"]),
        title=str(head["title"]).strip(),
        description=str(head["description"]).strip(),
        params=params,
        spec_text=text,
        spec_sha256=sha256_text(text),
        settings=dict(settings) if isinstance(settings, dict) else {},
    )


def grid(params: Sequence[ParamSpec]) -> Iterator[Params]:
    """The full product of every parameter's grid, in declared order."""
    names = [p.name for p in params]
    for combo in itertools.product(*(p.grid() for p in params)):
        yield dict(zip(names, combo, strict=True))


def params_key(params: Mapping[str, Value]) -> str:
    return "|".join(f"{k}={params[k]}" for k in sorted(params))
