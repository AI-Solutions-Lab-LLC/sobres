# options-hosting — delta (0018)

## ADDED Requirements

### Requirement: Persistent inexpensive cloud profile

The POC SHALL serve the existing SPA/API in a restricted Cloud Run profile with
durable operational state and immutable artifacts, without Cloud SQL or an active
SQLite database on ephemeral storage or a Cloud Storage mount.

#### Scenario: OH1 Restart and revision replacement
- **WHEN** the web service scales to zero, restarts or is replaced with another image revision
- **THEN** acknowledged users/configuration, recommendations, model versions, paper positions and job state SHALL survive
- **AND** no writable local SQLite fallback SHALL be used for hosted authoritative state

#### Scenario: OH2 Scoped adapter conformance
- **WHEN** the same new operational-repository contract suite runs against SQLite and Firestore
- **THEN** transactions, contention, rollback, version checks, pagination, schema upgrades and restoration SHALL satisfy the same domain behaviors
- **AND** selecting the hosted profile SHALL not imply Firestore implements unrelated Sobres portfolio/broker repositories

#### Scenario: OH3 Verified artifacts and protected data
- **WHEN** a worker publishes or a user requests an artifact
- **THEN** immutable IDs, schema/hash verification, private authorization and licensed retention SHALL be enforced
- **AND** an incomplete upload or hash mismatch SHALL prevent publication/use rather than fall back to an unverified file

### Requirement: Durable bounded work outside web requests

Hosted research execution SHALL not depend on an in-process
background thread or CPU allocated after an HTTP response.

#### Scenario: OH4 Dispatch interruption and lease recovery
- **WHEN** dispatch fails after durable enqueue, executions overlap, or a worker dies mid-run
- **THEN** reconciliation SHALL restart pending/reclaimable work and fencing SHALL reject stale-worker writes
- **AND** polling SHALL show durable progress/failure while retries remain bounded and publication stays idempotent

#### Scenario: OH5 Delays, cancellation and application quotas
- **WHEN** a scheduled scan misses its freshness deadline, a job is cancelled or scan/API budgets exhaust
- **THEN** the website SHALL show stale/cancelled/paused status and suppress affected new actionable entries
- **AND** the worker SHALL stop at a bounded checkpoint without losing the last complete result

### Requirement: Authenticated, reproducible deployment

The cloud profile SHALL have tested identity/role isolation, declared settings,
runtime secrets, health checks and a reproducible immutable-image deployment.
Sign-in is managed (ADR 0001, accepted 26 September 2026): Firebase
Authentication with Google sign-in and passwordless email links, verified on
the server, admitting only verified email addresses named in the allowlist
setting with an `owner` or `viewer` role, and answering with the server's own
signed session cookie. The deployment token has no part in the hosted profile.

#### Scenario: OH6 Fresh-browser access and internal-request isolation
- **WHEN** an allowlisted user logs in, an unlisted user attempts access, or an internal request presents a forged identity/signature
- **THEN** the service SHALL validate identity/audience/expiry and roles, admit only authorized research actions and reject forged internal requests
- **AND** browser sessions SHALL use secure cookie/CSRF controls without a local shared-token bypass

#### Scenario: OH18 Managed sign-in exchanged for a server session
- **WHEN** a browser presents a fresh Firebase identity token (Google or email link) to `POST /api/v1/auth/session`
- **THEN** the service SHALL verify its signature, issuer, audience, expiry and sign-in freshness, require a verified email address on the allowlist, and answer with an HttpOnly, Secure, SameSite=Strict session cookie bounded to eight hours together with the session's role and CSRF token
- **AND** a token that fails verification SHALL get 401 and an unverified or unlisted address 403, neither with a cookie; the health endpoint SHALL publish only the public browser configuration (browser key, auth domain, project) and never the signing key

#### Scenario: OH19 Roles gate configuration changes
- **WHEN** a viewer's session changes a setting or cancels a job, and an owner's session does the same
- **THEN** the viewer SHALL be refused with 403 naming the owner role while reads and registry commands stay available to both, and the owner SHALL be admitted
- **AND** a state-changing request that does not echo the session's CSRF token SHALL be refused with 403 whatever cookie it carries

#### Scenario: OH20 Sessions end and never bypass
- **WHEN** a session cookie is forged, tampered with, signed by another key or expired, or the deployment token is presented as a bearer header or cookie while `auth_backend` is `firebase`
- **THEN** the request SHALL be refused with 401, and `POST /api/v1/auth/logout` SHALL clear the session cookie
- **AND** a server started with `auth_backend=firebase` but no allowlist, browser key, project or signing key SHALL refuse to start with exit 3 naming the setting and its fix, and `sobres doctor` SHALL report the same line

#### Scenario: OH7 Deploy and diagnose the actual image
- **WHEN** the saved Terraform plan is applied through `deploy cloud-run apply` with the chosen project, region, digest, port, secret names and cost limits
- **THEN** the HTTPS app SHALL become reachable with working readiness checks, and doctor SHALL diagnose missing cloud/provider/auth prerequisites actionably without printing secrets
- **AND** recorded acceptance SHALL include a browser journey and bounded provider probe, not only a successful container build

### Requirement: Recoverable user state and honest costs

The deployment SHALL include tested consistent backups, safe restoration and
measured cost controls with separately budgeted market data.

#### Scenario: OH8 Restore into a fresh namespace
- **WHEN** a consistent backup is restored into a fresh namespace
- **THEN** all required operational records and artifact references SHALL pass integrity checks and the paper journey SHALL work
- **AND** the restoration SHALL demonstrate the 24h RPO/4h RTO targets or report explicit failures

#### Scenario: OH9 Workload and billing disclosure
- **WHEN** deployment preflight or the first-week usage review runs
- **THEN** it SHALL show workload limits and separate hosting, storage/build/logging and market data cost assumptions against approved budgets
- **AND** it SHALL explicitly distinguish application quotas from non-capping billing alerts and disclose already-consumed free-tier allowances

### Requirement: Terraform-managed infrastructure through the CLI

Hosted resources SHALL be created, changed and destroyed only by Terraform invoked
from the terminal-only `deploy cloud-run` commands, with `gcloud` and Terraform
prerequisites diagnosed before any plan runs and secret values never handled by
the deployment commands or by Terraform.

#### Scenario: OH10 Plan then apply the saved plan
- **WHEN** an operator runs `deploy cloud-run plan` and then `deploy cloud-run apply`
- **THEN** the CLI SHALL first verify `gcloud` authentication, project, the pinned Terraform version and the remote state bucket, write a saved plan with a resource summary, and apply exactly that plan
- **AND** an apply without a saved plan, with a stale plan, against local state, or issued through HTTP SHALL be refused with an actionable reason

#### Scenario: OH11 Destroy through the CLI protects data
- **WHEN** an operator runs `deploy cloud-run destroy` for an environment
- **THEN** the CLI SHALL print every resource the destroy plan removes, require the project ID typed back, and leave the artifact bucket, backup bucket, Firestore database and state bucket in place
- **AND** those data resources SHALL be removed only with `--include-data`, a second typed confirmation and a recorded verified export, after which a further plan SHALL report nothing left to destroy

#### Scenario: OH12 Secrets by name only
- **WHEN** doctor, plan or apply runs with a required Secret Manager secret missing, or with one present whose value was added by the owner through `gcloud secrets`
- **THEN** the missing secret SHALL be reported with the exact `gcloud secrets create` and `versions add` commands as its fix, and the present secret SHALL be referenced by name in Terraform and the runtime binding
- **AND** the deployment preflight/plan/apply path SHALL NOT read or print values, place them in Terraform variables, outputs or state, or accept them as CLI arguments; runtime adapters and explicitly opted-in integration tests may consume values in memory

### Requirement: Scoped identities and secret lifecycle verification

The deployment SHALL record exact secret names, version bindings and permitted
runtime/CI identities in the configured project. Protected service verification SHALL use
short-lived GCP identity without downloaded service-account keys and SHALL keep
untrusted code outside credential-bearing jobs.

#### Scenario: OH13 Runtime access and rotation are independently verified
- **WHEN** operator access succeeds but runtime/CI access is missing, or a selected credential is rotated
- **THEN** readiness SHALL remain incomplete until the actual consumer identity can read the selected version and pass a bounded provider probe
- **AND** only trusted reviewed workflow code SHALL receive credentials, with secret-scoped IAM and explicit mappings; GitHub secret metadata SHALL NOT count as value verification
- **AND** rotation SHALL cover both overlapping keys and immediate vendor revocation, pausing dependent jobs when necessary and never claiming rollback to an invalidated key

### Requirement: Human-only deployment, no local secrets, testable from the operator's machine

Hosted resources SHALL be created only by a human running the terminal-only
deployment commands. In cloud mode secret values SHALL live only in Secret
Manager in the configured project, SHALL be collected by a no-echo prompt and
forwarded from memory, and SHALL never be stored locally. The project and region
SHALL be configuration with no default. The deployed instance SHALL be testable
from the operator's machine through the CLI.

#### Scenario: OH14 Doctor names every missing secret and its fix
- **WHEN** `sobres doctor --cloud` runs with `SOBRES_SECRETS_BACKEND=gcp` and two required secrets absent from Secret Manager
- **THEN** it SHALL list each secret by name as `missing` with the fix `run: sobres secrets set <setting>`, report `gcloud` authentication, project, Terraform version, state bucket and IAM bindings, and print no value
- **AND** a secret-valued key found in the local config file SHALL be a failing line with the fix to remove it and re-enter it through `sobres secrets set`

#### Scenario: OH15 Secrets are entered once, in memory, never on disk
- **WHEN** `sobres secrets set massive_api_key` runs
- **THEN** it SHALL prompt without echo, forward the value from memory to `gcloud secrets versions add --data-file=-` in the configured project, and confirm the new version number
- **AND** the value SHALL appear in no file, argument, log, trace or Terraform variable, and `sobres secrets set massive_api_key <value>` SHALL be refused as a usage error

#### Scenario: OH16 Project and region are configuration with no default
- **WHEN** any cloud command runs without `SOBRES_GCP_PROJECT`
- **THEN** it SHALL exit 3 naming the setting and the `sobres config set gcp_project` fix before touching `gcloud` or Terraform
- **AND** no module, template or test SHALL carry a project identifier as a default

#### Scenario: OH17 The remote instance is verified from the operator's terminal
- **WHEN** `sobres deploy cloud-run test --env poc` runs after an apply
- **THEN** it SHALL check the health endpoint, sign in with the operator's own `gcloud` identity token, confirm an unlisted identity is rejected, run a bounded read journey through the hosted API and print each step's result
- **AND** `sobres open --remote poc` SHALL open the hosted URL from Terraform's outputs, and neither command SHALL submit a job, a promotion or an order
