---
change: 0024-ci-on-prs-deploy-on-main
depends_on: [0000-release-engineering, 0005-docker-distribution, 0006-landing-page]
status: proposed
---

# Tests run on pull requests, merges to main only deploy

Issue: https://github.com/AI-Solutions-Lab-LLC/sobres/issues/165

## Outcome

A merge to `main` starts no test, lint, type, audit or Lighthouse job. `gh run list --branch main`
shows only deploy workflows: Release (decide, build, publish to PyPI, GitHub release) and Landing
page (build, deploy). A pull request still runs the full gate once per push. The Docker Hub push
stays in `release.yml` but is off unless the repository variable `PUBLISH_DOCKER` is `true`.

## Why

Before this change one release merge ran the full matrix three times: the PR run, the
`push: [main]` run of `ci.yml`, and the `verify` job in `release.yml` that calls `ci.yml` again.
The Windows job alone is 17 to 19 minutes. The second and third runs prove nothing the PR did
not, because branch protection already sets `strict: true` (a PR must be up to date with `main`
before it merges), so the PR run is on the tree that lands.

The Docker Hub job also fails today on an unresolvable `aquasecurity/trivy-action@0.28.0`
(#159). Making the push optional stops that from failing every release while the pin is fixed.

## What changes

- `ci.yml`: triggers become `pull_request` and `workflow_dispatch`. No `push`, no `workflow_call`.
  The `cancel-in-progress` expression is unchanged.
- `release.yml`: the `verify` job is removed; `build` no longer needs it. `docker` gains
  `&& vars.PUBLISH_DOCKER == 'true'`.
- `codeql.yml`: the `push` trigger is removed. Pull requests and the weekly schedule stay.
- `pages.yml`: the Lighthouse audit runs on pull requests only. On `main` the job builds and deploys.
- `docs/RELEASING.md`, `docs/DEPLOYING.md`: flow diagram without `verify`; Docker Hub is opt-in.

## Non-goals

- No change to which checks a PR runs, or to the required check `All checks passed`.
- No merge queue. `strict: true` already gives the same-tree guarantee.
- No fix for #159 (the trivy pin). It matters only when `PUBLISH_DOCKER` is turned on.

## Risks

- A merge that was green on its PR but broken on the merged tree cannot happen while `strict`
  stays on. If protection is loosened, this change removes the safety net; the spec pins that
  `strict` is a precondition.
- `build` at release time still runs its wheel, sdist and version assertions. That is building,
  not retesting.
