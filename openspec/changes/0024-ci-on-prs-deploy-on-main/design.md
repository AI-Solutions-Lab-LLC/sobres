# Design: tests on PRs, deploys on main

## Trigger map after the change

| Workflow | pull_request | push to main | other |
|---|---|---|---|
| CI (`ci.yml`) | full gate | none | `workflow_dispatch` for a manual rerun |
| CodeQL | analyze | none | weekly schedule |
| Landing page | build + Lighthouse | build, deploy | `workflow_dispatch` |
| Release | none | decide, build, publish, tag | `workflow_dispatch` (TestPyPI or PyPI) |
| Live providers | none | none | Monday schedule, dispatch |

## Why dropping `verify` is safe

Branch protection on `main` has `required_status_checks.strict: true` with the single context
`All checks passed`. GitHub refuses to merge a PR whose base is behind `main`, so the commit
that lands is the tree the PR's CI ran on (with a squash or merge commit, the same content).
`verify` re-proved that on the same content. The release `build` job keeps its own wheel/sdist
assertions and the `decide` gate keeps PyPI immutability from turning into a red run.

## Docker Hub

Kept in `release.yml`, off by default: `if: ... && vars.PUBLISH_DOCKER == 'true'`. A repository
variable, not a workflow input, because the job needs the wheel from a real publish run and a
dispatch on an already-released version publishes nothing. The container check on PRs
(`ci.yml` `docker` job) stays; it builds and smoke-tests, it does not push.

## Rejected

- **Merge queue.** More setup, and `strict` gives the same guarantee for one repo.
- **`workflow_run` chaining release after CI.** Would still run CI on main or wait on a PR run
  that is not tied to the merge commit.
- **Deleting the docker job.** The owner wants the option kept.
