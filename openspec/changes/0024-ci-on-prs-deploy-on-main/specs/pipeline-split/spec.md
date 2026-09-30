# pipeline-split. delta (0024)

## ADDED Requirements

### Requirement: Only pull requests run the test gate

`ci.yml` SHALL trigger on `pull_request` and `workflow_dispatch` only. It SHALL NOT trigger on
`push` and SHALL NOT be callable from another workflow. `codeql.yml` SHALL NOT trigger on `push`.

#### Scenario: PS1 CI has no push or call trigger
- **WHEN** `ci.yml` is parsed
- **THEN** its triggers SHALL be exactly `pull_request` and `workflow_dispatch`
- **AND** `codeql.yml` SHALL have no `push` trigger

### Requirement: A release does not retest

`release.yml` SHALL NOT call `ci.yml` and SHALL NOT contain a `verify` job. `build` SHALL depend on
`decide` only.

#### Scenario: PS2 No verify job
- **WHEN** `release.yml` is parsed
- **THEN** no job SHALL use `./.github/workflows/ci.yml`
- **AND** `build.needs` SHALL be `decide`

### Requirement: The Docker Hub push is optional

The `docker` job in `release.yml` SHALL run only when the version gate passes, the target is
`pypi`, and the repository variable `PUBLISH_DOCKER` equals `true`.

#### Scenario: PS3 Docker is opt-in
- **WHEN** `PUBLISH_DOCKER` is unset
- **THEN** a release SHALL publish to PyPI and tag the GitHub release without running the docker job

### Requirement: The landing page audit runs on pull requests

`pages.yml` SHALL run Lighthouse only for `pull_request` events, and SHALL still build and deploy on push.

#### Scenario: PS4 No audit on main
- **WHEN** `pages.yml` runs on `push`
- **THEN** the Lighthouse step SHALL be skipped and the deploy job SHALL run after `build`

### Requirement: Same-tree guarantee is a precondition

The pipeline SHALL rely on branch protection `required_status_checks.strict: true` and the check
`All checks passed`. `docs/RELEASING.md` SHALL say so.

#### Scenario: PS5 Docs name the precondition
- **WHEN** `docs/RELEASING.md` is read
- **THEN** it SHALL state that PRs must be up to date before merge and that a release does not rerun CI
