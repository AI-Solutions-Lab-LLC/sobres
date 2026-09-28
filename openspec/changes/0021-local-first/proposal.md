---
change: 0021-local-first
depends_on: [0003-local-persistence, 0005-docker-distribution, 0018-pre-earnings-options-poc, 0020-keys-and-clean-uninstall]
status: implemented
---

# sobres is local-first

## Outcome

sobres runs on the user's machine and nowhere else. A fresh install keeps its
data in a SQLite file in the user data directory and its API keys in a `0600`
config file. No command talks to Google Cloud, no setting names a cloud
project, and the package installs no Google Cloud library. Someone upgrading
from a 1.x cloud-mode install keeps a working tool: the old keys in their
config file are ignored, `sobres doctor` names them, and `sobres config unset`
removes them.

## Why

The owner decided on 2026-09-28 (issues #113 and #114) that sobres is a
local CLI first. The hosted profile added in 0018 (D3 managed sign-in, D4
Secret Manager and Cloud Run) was the largest and least used part of the code:
a Terraform module, a Firestore adapter, a Firebase sign-in flow, a second
authentication model in the API, a `cloud` extra and a local-or-cloud question
at the start of `sobres init`. Every new command had to be checked against both
modes. Removing it makes the product match what people run.

## What changes

- Commands removed: `secrets set`, `secrets list`,
  `deploy cloud-run check|plan|apply|destroy`, `doctor --cloud` and
  `init --mode`. The Docker commands `deploy check|compose|env|health` (0005)
  stay; they are self-hosted, not cloud.
- Settings removed: `gcp_project`, `gcp_region`, `secrets_backend`,
  `cloud_env`, `auth_backend`, `auth_allowlist`, `firebase_web_key`,
  `session_signing_key`. They are listed in `RETIRED_SETTINGS` with version
  2.0.0.
- Code removed: `sobres.cloud` (tool wrappers, Secret Manager, identity
  verifier, the Terraform module and bootstrap), the Firestore storage adapter,
  `sobres.api.identity` and the Firebase branch of the API (session route,
  session cookie, CSRF, roles), the sign-in page in the frontend and its
  `firebase` dependency, the `cloud` extra, and the Terraform step in CI.
- A `firestore://` `db_url` exits 3 with the way out: unset `db_url` and use
  the default SQLite database.
- `terminal_only()` moves from the deleted `secrets.py` to
  `sobres/cli/terminal.py`.
- Version 2.0.0: removing commands and settings is a breaking change.

## Non-goals

- Deleting anything in a user's Google Cloud project. sobres never had
  credentials to do that outside `deploy cloud-run destroy`, which is gone; the
  changelog tells users to remove those resources in the console.
- Migrating data out of Firestore into SQLite.
- Changing the deployment-token authentication of the local web UI.
- Rewriting the 0018 and 0019 plans; those changes are edited separately.

## Risks

- A 1.x user's config file carries removed keys. Before this change an unknown
  key in the file was a configuration error that broke every command. The
  retired-settings list keeps those files working.
- A user who relied on the hosted profile loses it. The upgrade note in the
  changelog says what is left running in their project and how to remove it.
