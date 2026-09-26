"""Fake ``gcloud`` and ``terraform`` binaries for the cloud deployment tests.

The CLI under test shells out to whatever ``gcloud`` and ``terraform`` it
finds on ``PATH``; these stand-ins go first on that path and speak just enough
of each tool's dialect for the D4a commands. Their world lives in a JSON file
named by ``SOBRES_FAKE_CLOUD_STATE`` (the fake's own variable, read by the
fake only); without it every process starts from a blank, authenticated
project with the FRED secret present, which is what the invariant suite needs.

A secret's *value* is never stored: ``secrets versions add`` records its
SHA-256, so a test can prove the exact value arrived on stdin while asserting
that it appears in no file the CLI wrote.

Run as a script (``python cloud_fake.py gcloud <args>``) by the wrapper scripts
``install_fake_binaries`` writes; imported by the tests for the helpers.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
from pathlib import Path
from typing import Any

STATE_ENV = "SOBRES_FAKE_CLOUD_STATE"
DEFAULT_ACCOUNT = "operator@example.com"
DEFAULT_TERRAFORM = "1.9.8"
PROJECT = "sobres-test-project"
REGION = "us-central1"
IMAGE = "aisolutionslab/sobres@sha256:" + "ab" * 32
DATA_RESOURCES = [
    "google_firestore_database.main",
    "google_storage_bucket.artifacts",
    "google_storage_bucket.backups",
]
COMPUTE_RESOURCES = [
    'google_cloud_run_v2_job.research["check"]',
    'google_cloud_run_v2_job.research["scan"]',
    "google_cloud_run_v2_service.web[0]",
    'google_cloud_scheduler_job.research["check"]',
    'google_cloud_scheduler_job.research["scan"]',
    'google_secret_manager_secret_iam_member.web["SOBRES_FRED_API_KEY"]',
    'google_secret_manager_secret_iam_member.web["SOBRES_SESSION_SIGNING_KEY"]',
    "google_cloud_run_v2_service_iam_member.public[0]",
    "google_service_account.jobs[0]",
    "google_service_account.scheduler[0]",
    "google_service_account.web[0]",
]
FRED_SECRET = "sobres-api-key-fred-key"
SESSION_SECRET = "sobres-session-signing-key"
ALLOWLIST = "owner@example.com:owner,viewer@example.com"
FIREBASE_WEB_KEY = "AIzaFakeBrowserKey"
SERVICE = "google_cloud_run_v2_service.web[0]"
SERVICE_URL = "https://sobres-poc-web-abc123-uc.a.run.app"
JOBS = ['google_cloud_run_v2_job.research["check"]', 'google_cloud_run_v2_job.research["scan"]']
SCHEDULES = [
    'google_cloud_scheduler_job.research["check"]',
    'google_cloud_scheduler_job.research["scan"]',
]


# --------------------------------------------------------------------------- #
# State
# --------------------------------------------------------------------------- #


def _state_path() -> Path | None:
    raw = os.environ.get(STATE_ENV)
    return Path(raw) if raw else None


def load_state() -> dict[str, Any]:
    path = _state_path()
    if path is not None and path.exists():
        return dict(json.loads(path.read_text(encoding="utf-8")))
    return {}


def save_state(state: dict[str, Any]) -> None:
    path = _state_path()
    if path is not None:
        path.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")


def _secrets(state: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    if "secrets" not in state:
        state["secrets"] = {FRED_SECRET: [{"n": 1}], SESSION_SECRET: [{"n": 1}]}
    return state["secrets"]  # type: ignore[no-any-return]


# --------------------------------------------------------------------------- #
# gcloud
# --------------------------------------------------------------------------- #


def gcloud(args: list[str], stdin: str) -> int:
    state = load_state()
    state.setdefault("calls", []).append(["gcloud", *args])
    code = _gcloud(state, args, stdin)
    save_state(state)
    return code


def _service_accounts(state: dict[str, Any]) -> list[str]:
    if SERVICE not in set(state.get("resources", [])):
        return []
    return [f"sobres-poc-{role}@{PROJECT}.iam.gserviceaccount.com" for role in ("web", "jobs")]


def _gcloud(state: dict[str, Any], args: list[str], stdin: str) -> int:
    resources = set(state.get("resources", []))
    if args[:2] == ["auth", "list"]:
        if state.get("unauthenticated"):
            return 0
        print(state.get("account", DEFAULT_ACCOUNT))
        return 0
    if args[:2] == ["projects", "describe"]:
        project = args[2]
        allowed = state.get("projects")
        if allowed is not None and project not in allowed:
            print(f"ERROR: project {project} not found or permission denied", file=sys.stderr)
            return 1
        print(project)
        return 0
    if args[:2] == ["projects", "get-iam-policy"]:
        default = [{"role": "roles/owner", "members": [f"user:{DEFAULT_ACCOUNT}"]}]
        print(json.dumps({"bindings": state.get("iam", default)}))
        return 0
    if args[:3] == ["storage", "buckets", "describe"]:
        name = args[3].removeprefix("gs://")
        buckets = state.get("buckets")
        if buckets is not None and name not in buckets:
            print(f"ERROR: bucket {name} not found", file=sys.stderr)
            return 1
        print(name)
        return 0
    if args[:2] == ["secrets", "describe"]:
        if args[2] not in _secrets(state):
            print("ERROR: NOT_FOUND", file=sys.stderr)
            return 1
        print(f"projects/123/secrets/{args[2]}")
        return 0
    if args[:2] == ["secrets", "create"]:
        _secrets(state).setdefault(args[2], [])
        print(f"Created secret [{args[2]}].", file=sys.stderr)
        return 0
    if args[:3] == ["secrets", "versions", "list"]:
        versions = _secrets(state).get(args[3])
        if versions is None:
            print("ERROR: NOT_FOUND", file=sys.stderr)
            return 1
        print(
            json.dumps(
                [
                    {
                        "name": f"projects/123/secrets/{args[3]}/versions/{v['n']}",
                        "state": "ENABLED",
                    }
                    for v in versions
                ]
            )
        )
        return 0
    if args[:3] == ["secrets", "versions", "add"]:
        name = args[3]
        if "--data-file=-" not in args:
            print("ERROR: this fake only accepts --data-file=-", file=sys.stderr)
            return 1
        versions = _secrets(state).get(name)
        if versions is None:
            print("ERROR: NOT_FOUND", file=sys.stderr)
            return 1
        number = len(versions) + 1
        versions.append({"n": number, "sha256": hashlib.sha256(stdin.encode("utf-8")).hexdigest()})
        print(f"projects/123/secrets/{name}/versions/{number}")
        return 0
    if args[:2] == ["secrets", "get-iam-policy"]:
        name = args[2]
        if name not in _secrets(state):
            print("ERROR: NOT_FOUND", file=sys.stderr)
            return 1
        members = [f"serviceAccount:{sa}" for sa in _service_accounts(state)]
        if name == SESSION_SECRET:  # the module binds the web identity alone to this one
            members = [m for m in members if "-web@" in m]
        override = state.get("secret_accessors", {}).get(name)
        if override is not None:
            members = list(override)
        bindings = (
            [{"role": "roles/secretmanager.secretAccessor", "members": members}] if members else []
        )
        print(json.dumps({"bindings": bindings}))
        return 0
    if args[:3] == ["run", "services", "describe"]:
        if SERVICE not in resources:
            print("ERROR: NOT_FOUND", file=sys.stderr)
            return 1
        print(
            json.dumps(
                {
                    "metadata": {"name": args[3]},
                    "spec": {
                        "template": {"spec": {"containers": [{"image": state.get("image", IMAGE)}]}}
                    },
                    "status": {
                        "url": SERVICE_URL,
                        "latestReadyRevisionName": f"{args[3]}-00001-abc",
                        "conditions": [
                            {"type": "Ready", "status": "False" if state.get("unready") else "True"}
                        ],
                    },
                }
            )
        )
        return 0
    if args[:3] == ["run", "jobs", "describe"]:
        if not resources & set(JOBS):
            print("ERROR: NOT_FOUND", file=sys.stderr)
            return 1
        print(json.dumps({"metadata": {"name": args[3]}}))
        return 0
    if args[:4] == ["run", "jobs", "executions", "list"]:
        job = next(a[len("--job=") :] for a in args if a.startswith("--job="))
        print(json.dumps(state.get("executions", {}).get(job, [])))
        return 0
    if args[:3] == ["scheduler", "jobs", "describe"]:
        if not resources & set(SCHEDULES):
            print("ERROR: NOT_FOUND", file=sys.stderr)
            return 1
        paused = args[3] in state.get("paused", [])
        print(
            json.dumps(
                {
                    "name": args[3],
                    "state": "PAUSED" if paused else "ENABLED",
                    "schedule": "30 22 * * 1-5",
                    "timeZone": "America/New_York",
                }
            )
        )
        return 0
    print(f"fake gcloud: unsupported arguments {args}", file=sys.stderr)
    return 1


# --------------------------------------------------------------------------- #
# terraform
# --------------------------------------------------------------------------- #


def _vars(args: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for arg in args:
        if arg.startswith("-var="):
            key, _, value = arg[len("-var=") :].partition("=")
            out[key] = value
    return out


def terraform(args: list[str]) -> int:
    state = load_state()
    state.setdefault("calls", []).append(["terraform", *args])
    code = _terraform(state, args)
    save_state(state)
    return code


def _terraform(state: dict[str, Any], args: list[str]) -> int:
    resources = set(state.get("resources", []))
    if args[:1] == ["version"]:
        print(json.dumps({"terraform_version": state.get("terraform_version", DEFAULT_TERRAFORM)}))
        return 0
    if args[:1] == ["init"]:
        if not any(a.startswith("-backend-config=bucket=") for a in args):
            print("Error: no backend bucket given", file=sys.stderr)
            return 1
        Path(".terraform").mkdir(exist_ok=True)
        print("Terraform has been successfully initialized!")
        return 0
    if args[:2] == ["state", "pull"]:
        print(
            json.dumps(
                {
                    "serial": state.get("serial", 0),
                    "resources": [{"address": a} for a in sorted(resources)],
                }
            )
        )
        return 0
    if args[:1] == ["plan"]:
        variables = _vars(args)
        out = next(a[len("-out=") :] for a in args if a.startswith("-out="))
        destroy = "-destroy" in args
        protect = variables.get("protect_data", "true") == "true"
        if destroy:
            if protect and resources & set(DATA_RESOURCES):
                print("Error: deletion protection is enabled", file=sys.stderr)
                return 1
            desired: set[str] = set()
        else:
            desired = set(DATA_RESOURCES)
            if variables.get("deploy_compute", "true") == "true":
                if "@sha256:" not in variables.get("image", ""):
                    print("Error: image must be pinned by digest", file=sys.stderr)
                    return 1
                desired |= set(COMPUTE_RESOURCES)
        creates = sorted(desired - resources)
        deletes = sorted(resources - desired)
        updates = (
            sorted(resources & set(DATA_RESOURCES) & desired)
            if protect != state.get("protect_data", True)
            else []
        )
        plan = {
            "serial": state.get("serial", 0),
            "creates": creates,
            "deletes": deletes,
            "updates": updates,
            "protect_data": protect,
        }
        Path(out).write_text(json.dumps(plan), encoding="utf-8")
        return 2 if (creates or deletes or updates) else 0
    if args[:2] == ["show", "-json"]:
        plan = json.loads(Path(args[2]).read_text(encoding="utf-8"))
        changes = (
            [{"address": a, "change": {"actions": ["create"]}} for a in plan["creates"]]
            + [{"address": a, "change": {"actions": ["delete"]}} for a in plan["deletes"]]
            + [{"address": a, "change": {"actions": ["update"]}} for a in plan["updates"]]
        )
        print(json.dumps({"format_version": "1.2", "resource_changes": changes}))
        return 0
    if args[:1] == ["apply"]:
        plan = json.loads(Path(args[-1]).read_text(encoding="utf-8"))
        if plan["serial"] != state.get("serial", 0):
            print("Error: saved plan is stale", file=sys.stderr)
            return 1
        resources = (resources - set(plan["deletes"])) | set(plan["creates"])
        state["resources"] = sorted(resources)
        state["protect_data"] = plan["protect_data"]
        state["serial"] = state.get("serial", 0) + 1
        print("Apply complete!")
        return 0
    if args[:2] == ["output", "-json"]:
        compute = SERVICE in resources
        outputs: dict[str, Any] = {
            "artifact_bucket": {"value": f"{PROJECT}-sobres-poc-artifacts"},
            "backup_bucket": {"value": f"{PROJECT}-sobres-poc-backups"},
            "firestore_database": {"value": "sobres-poc"},
            "secret_names": {
                "value": {"fred_api_key": FRED_SECRET, "session_signing_key": SESSION_SECRET}
            },
            "sign_in": {
                "value": {
                    "backend": "firebase",
                    "allowlist": ALLOWLIST,
                    "auth_domain": f"{PROJECT}.firebaseapp.com",
                    "authorize_host": SERVICE_URL.removeprefix("https://"),
                }
                if compute
                else None
            },
            "service_url": {"value": SERVICE_URL if compute else None},
            "service_name": {"value": "sobres-poc-web" if compute else None},
            "image": {"value": state.get("image", IMAGE) if compute else None},
            "job_names": {
                "value": {"check": "sobres-poc-check", "scan": "sobres-poc-scan"} if compute else {}
            },
            "service_accounts": {
                "value": {
                    "web": f"sobres-poc-web@{PROJECT}.iam.gserviceaccount.com",
                    "jobs": f"sobres-poc-jobs@{PROJECT}.iam.gserviceaccount.com",
                    "scheduler": f"sobres-poc-scheduler@{PROJECT}.iam.gserviceaccount.com",
                }
                if compute
                else {}
            },
        }
        print(json.dumps(outputs))
        return 0
    print(f"fake terraform: unsupported arguments {args}", file=sys.stderr)
    return 1


# --------------------------------------------------------------------------- #
# Installation into a test's PATH
# --------------------------------------------------------------------------- #


def install_fake_binaries(bin_dir: Path) -> Path:
    """Write ``gcloud`` and ``terraform`` wrappers (plus ``.cmd`` on Windows) into ``bin_dir``."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = Path(__file__).resolve()
    for tool in ("gcloud", "terraform"):
        if sys.platform == "win32":
            wrapper = bin_dir / f"{tool}.cmd"
            wrapper.write_text(
                f'@echo off\r\n"{sys.executable}" "{script}" {tool} %*\r\n', encoding="utf-8"
            )
        else:
            wrapper = bin_dir / tool
            wrapper.write_text(
                f'#!/bin/sh\nexec "{sys.executable}" "{script}" {tool} "$@"\n', encoding="utf-8"
            )
            wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return bin_dir


def cloud_environment(
    env: dict[str, str],
    tmp_path: Path,
    *,
    state: dict[str, Any] | None = None,
    backend: str = "gcp",
) -> tuple[dict[str, str], Path]:
    """An isolated environment whose ``gcloud``/``terraform`` are the fakes.

    Returns the environment overlay for the ``cli`` fixture and the state file path.
    """
    bin_dir = install_fake_binaries(tmp_path / "fakebin")
    state_path = tmp_path / "fake-cloud-state.json"
    if state is not None:
        state_path.write_text(json.dumps(state), encoding="utf-8")
    # A child process on Windows needs the system's launcher variables even in an
    # otherwise isolated environment; on POSIX these are simply absent.
    passthrough = {
        k: os.environ[k] for k in ("SYSTEMROOT", "COMSPEC", "PATHEXT") if k in os.environ
    }
    overlay = {
        **passthrough,
        **env,
        "PATH": str(bin_dir) + os.pathsep + env.get("PATH", ""),
        STATE_ENV: str(state_path),
        "SOBRES_GCP_PROJECT": PROJECT,
        "SOBRES_GCP_REGION": REGION,
        "SOBRES_SECRETS_BACKEND": backend,
        # The compute tier signs people in through the allowlist and the browser key (D3).
        "SOBRES_AUTH_ALLOWLIST": ALLOWLIST,
        "SOBRES_FIREBASE_WEB_KEY": FIREBASE_WEB_KEY,
    }
    if backend == "gcp":
        overlay["SOBRES_DB_URL"] = ""  # all cloud: a cloud install keeps no local database
    return overlay, state_path


def read_state(path: Path) -> dict[str, Any]:
    return dict(json.loads(path.read_text(encoding="utf-8"))) if path.exists() else {}


def calls(path: Path, tool: str) -> list[list[str]]:
    return [c[1:] for c in read_state(path).get("calls", []) if c[0] == tool]


if __name__ == "__main__":
    tool_name, tool_args = sys.argv[1], sys.argv[2:]
    if tool_name == "gcloud":
        raise SystemExit(
            gcloud(tool_args, sys.stdin.read() if "--data-file=-" in tool_args else "")
        )
    raise SystemExit(terraform(tool_args))
