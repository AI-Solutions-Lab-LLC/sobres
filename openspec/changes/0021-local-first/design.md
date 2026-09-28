# Design: sobres is local-first

## What was removed

| Area | Removed | Kept |
|---|---|---|
| Commands | `secrets.set`, `secrets.list`, `deploy.cloud_run.{check,plan,apply,destroy}`, `doctor --cloud`, `init --mode` | `deploy.{check,compose,env,health}` (Docker, 0005) |
| Settings | `gcp_project`, `gcp_region`, `secrets_backend`, `cloud_env`, `auth_backend`, `auth_allowlist`, `firebase_web_key`, `session_signing_key` | every other setting |
| Storage | `data/storage/adapters/firestore.py` and its registration | the SQLite adapter and the storage port |
| API | `api/identity.py`, `POST /api/v1/auth/session`, the session cookie, CSRF check and owner/viewer roles | the deployment token (`/auth/login`, `/auth/logout`, `/auth/me`), unchanged |
| Doctor | the `cloud` flag on `Check` and `run_checks`, every cloud check, the `mode` check, the cloud-mode skips on storage checks, the Firebase half of `auth`, the `cloud` extras entry | `auth` reports the token backend |
| Frontend | `auth/firebase.ts`, `components/SignInGate.tsx`, the `firebase` dependency and its chunk, the CSRF header | the token sign-in |
| Packaging | the `cloud` extra and its place in `all`; `cloud` in the Docker image's extras | |
| CI | the Terraform fmt and validate step | the lint job it sat in |

`Config.cloud_mode`, `Config.local_database_conflict` and `Config.cloud_project`
went with them, and so did every branch that read them (storage opening,
deploy checks, uninstall, doctor key collection, `config set`).

`terminal_only()` lived in `cli/commands/secrets.py` and `uninstall` imports it,
so it moved to `cli/terminal.py`. `trade` keeps its own stricter gate.

## Retired settings

`settings.py` declares `RETIRED_SETTINGS: dict[str, str]`, key to the version
that removed it, and `retired_setting(key)`. Three places read it:

1. `config.resolve()` drops a retired key from the file values before the
   unknown-key check and records it on `Config.retired_keys`. Nothing else
   changes: every other value in the file still resolves.
2. The doctor check `retired-settings` (category `configuration`) is `ok` when
   the list is empty and `warn` otherwise, naming each key with its version and
   carrying `sobres config unset <key>` for each as the fix. A warning, not a
   failure: the tool works, the file is just untidy.
3. `sobres config unset` accepts a retired key as well as a declared one. Any
   other unknown key is still refused with exit 3.

Environment variables need no code. Nothing reads `SOBRES_GCP_PROJECT` and the
rest any more, so a leftover export has no effect.

A new retirement is one line in the dict. The list is never pruned: a file from
any older version must keep working.

## Firestore URLs

`data/storage/base.py` keeps `REMOVED_BACKENDS = {"firestore": "2.0.0"}`.
`open_storage()` checks it before the backend lookup and raises
`ConfigurationError` (exit 3): the backend was removed in 2.0.0, and the hint is
`sobres config unset db_url` plus unsetting `SOBRES_DB_URL`. The doctor `db-url`
check reports the same message as a failing line. Without this, the user would
get the generic "no storage backend for URL scheme" error, which does not say
the backend existed or what to do.

## Rejected alternatives

- **Keep the cloud code behind an "experimental" flag.** It would still need
  tests, CI time, dependency updates and a second branch in every command that
  touches storage or secrets. The owner's decision is that nobody should run it.
- **Hide the cloud commands but leave the code.** Hidden code still ships in the
  wheel, still pulls a Terraform module into the package, and still has to pass
  the parity and invariant tests. It would rot without users.
- **Treat retired keys as unknown and tell users to edit the file.** Every
  command would exit 3 on upgrade until the user fixed the file by hand. The
  retired list costs a dict and one check.
- **Delete retired keys from the file automatically.** Commands never rewrite
  the config file as a side effect; `doctor --fix` never touches settings. The
  user runs `config unset` when they choose to.
