"""The two binaries the cloud commands drive: ``gcloud`` and ``terraform``.

Every call is a subprocess with an explicit argument list, a bounded timeout
and captured output. A secret value travels to ``gcloud`` on **stdin only**
(``--data-file=-``); nothing here puts one in an argument, and the argument
list is the only thing logged. Tests put fake binaries on ``PATH``, which is
why the lookup honours the environment it is handed rather than the process's.
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from sobres.core.errors import ConfigurationError, SobresError
from sobres.observability import get_logger

TIMEOUT_S = 600.0
"""A Terraform apply can legitimately take minutes; a hung call still ends."""

GCLOUD_INSTALL_HINT = (
    "install the gcloud CLI (https://cloud.google.com/sdk/docs/install), then run: "
    "gcloud auth login && gcloud auth application-default login"
)
TERRAFORM_MIN = (1, 9, 0)
TERRAFORM_MAX_EXCLUSIVE = (2, 0, 0)
TERRAFORM_INSTALL_HINT = (
    "install Terraform >= 1.9 and < 2.0 (https://developer.hashicorp.com/terraform/install)"
)


@dataclass(frozen=True)
class ProcessResult:
    argv: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


Runner = Callable[[Sequence[str], str | None, Path | None, Mapping[str, str] | None], ProcessResult]


def run_process(
    argv: Sequence[str],
    stdin: str | None,
    cwd: Path | None,
    environ: Mapping[str, str] | None,
) -> ProcessResult:
    """Run ``argv`` to completion; never raises on a non-zero exit."""
    try:
        completed = subprocess.run(  # argv is a list built by this module, never a shell string
            list(argv),
            input=stdin if stdin is not None else "",
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=str(cwd) if cwd is not None else None,
            env=dict(environ) if environ is not None else None,
            timeout=TIMEOUT_S,
        )
    except subprocess.TimeoutExpired as exc:
        raise SobresError(
            f"{argv[0]} did not finish within {TIMEOUT_S:.0f}s",
            hint="check the network and retry; a partial Terraform run is safe to re-plan",
        ) from exc
    return ProcessResult(tuple(argv), completed.returncode, completed.stdout, completed.stderr)


class CloudTools:
    """Locate and run ``gcloud`` and ``terraform`` from the environment handed in."""

    def __init__(
        self,
        environ: Mapping[str, str],
        *,
        runner: Runner = run_process,
    ) -> None:
        self._environ = dict(environ)
        self._runner = runner
        self._log = get_logger("sobres.cloud")

    def path_to(self, name: str) -> str | None:
        return shutil.which(name, path=self._environ.get("PATH"))

    def _run(
        self,
        name: str,
        args: Sequence[str],
        *,
        stdin: str | None = None,
        cwd: Path | None = None,
        extra_env: Mapping[str, str] | None = None,
        install_hint: str,
    ) -> ProcessResult:
        binary = self.path_to(name)
        if binary is None:
            raise ConfigurationError(f"{name} is not installed or not on PATH", hint=install_hint)
        argv = [binary, *args]
        # The child sees the environment this run resolved (the process environment in the
        # CLI), plus Terraform's own automation switches when the tool is Terraform.
        environ = {**self._environ, **(extra_env or {})}
        # The argument list never carries a secret (values travel on stdin), so it is safe
        # to log; stdin is deliberately not.
        self._log.debug("cloud.exec", tool=name, args=list(args))
        result = self._runner(argv, stdin, cwd, environ)
        self._log.debug("cloud.exit", tool=name, returncode=result.returncode)
        return result

    def gcloud(self, *args: str, stdin: str | None = None) -> ProcessResult:
        return self._run("gcloud", args, stdin=stdin, install_hint=GCLOUD_INSTALL_HINT)

    def terraform(
        self, *args: str, cwd: Path, extra_env: Mapping[str, str] | None = None
    ) -> ProcessResult:
        env = {"TF_IN_AUTOMATION": "1", "TF_INPUT": "0", **(extra_env or {})}
        return self._run(
            "terraform", args, cwd=cwd, extra_env=env, install_hint=TERRAFORM_INSTALL_HINT
        )


def parse_version(text: str) -> tuple[int, ...] | None:
    """``1.9.8`` → ``(1, 9, 8)``; anything unparseable → None."""
    parts: list[int] = []
    for piece in text.strip().lstrip("v").split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) if parts else None


def terraform_version_in_range(version: tuple[int, ...]) -> bool:
    return TERRAFORM_MIN <= version < TERRAFORM_MAX_EXCLUSIVE
