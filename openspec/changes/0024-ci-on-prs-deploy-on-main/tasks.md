# Tasks

One branch, one PR, `Closes #165`.

- [x] **1. `ci.yml`: triggers `pull_request` + `workflow_dispatch`; drop `push`, `workflow_call`** →
      `tests/architecture/test_pipeline_split.py::test_ci_runs_only_on_pull_requests_and_dispatch`
- [x] **2. `codeql.yml`: drop `push`** → `::test_codeql_does_not_run_on_push`
- [x] **3. `release.yml`: remove `verify`, `build` needs `decide`** → `::test_release_does_not_retest`
- [x] **4. `release.yml` docker job gated on `vars.PUBLISH_DOCKER == 'true'`; update `test_deployment_files.py`** →
      `::test_docker_push_is_opt_in`
- [x] **5. `pages.yml`: Lighthouse on `pull_request` only** → `::test_pages_audit_is_pull_request_only`
- [x] **6. Docs: `RELEASING.md` flow and precondition, `DEPLOYING.md` opt-in** → `::test_releasing_doc_describes_the_split`
- [ ] **7. Proof: `gh run list --branch main` after merge shows only Release and Landing page; no `Test ...` jobs**
