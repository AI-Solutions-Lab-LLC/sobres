"""Fail a pull request that closes no GitHub issue.

Env: PR_BODY, PR_AUTHOR, LINKED_ISSUES.

LINKED_ISSUES is the ``closingIssuesReferences`` count GitHub reports for the PR. It
covers closing keywords in the body and issues linked from the PR sidebar, and it only
counts issues that exist, so it wins when present. When the API step could not run
(LINKED_ISSUES empty), the body is checked for a closing keyword instead. Bot authors
(``*[bot]``) are exempt: Dependabot cannot open issues.

Rule and rationale: .claude/rules/pr-issue-link.md.
"""

from __future__ import annotations

import os
import re
import sys

CLOSING_RE = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b:?\s+"
    r"(?:[\w.-]+/[\w.-]+#\d+|#\d+|https://github\.com/[\w.-]+/[\w.-]+/issues/\d+)",
    re.IGNORECASE,
)


def issue_link_error(body: str, author: str, linked: str) -> str | None:
    """The failure message, or None when the PR is linked or exempt."""
    if author.endswith("[bot]"):
        return None
    if linked.strip():
        if int(linked) > 0:
            return None
    elif CLOSING_RE.search(body):
        return None
    return (
        "issue gate: this PR closes no GitHub issue. Every PR, fixes and releases included, "
        "must close the issue it resolves. Find one with `gh issue list --search <keywords>` "
        "or create it with `gh issue create`, then add `Closes #<n>` to the PR body (or link "
        "it from the PR sidebar) and re-run this check. `Refs #<n>` does not link. "
        "See .claude/rules/pr-issue-link.md."
    )


def main() -> int:
    error = issue_link_error(
        os.environ.get("PR_BODY", ""),
        os.environ.get("PR_AUTHOR", ""),
        os.environ.get("LINKED_ISSUES", ""),
    )
    if error:
        print(f"::error::{error}")
        return 1
    print("This PR closes a linked issue.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
