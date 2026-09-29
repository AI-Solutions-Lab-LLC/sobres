"""Fail a pull request that closes no GitHub issue.

Env: PR_BODY, PR_AUTHOR, LINKED_ISSUES, KEYWORD_ISSUES, GITHUB_REPOSITORY.

LINKED_ISSUES is the ``closingIssuesReferences`` count GitHub reports for the PR. It
covers closing keywords in the body and issues linked from the PR sidebar, and it only
counts issues that exist. GitHub records it only while the PR's base is the default
branch, and does not re-read the body when a stacked PR is retargeted after its base
merges, so a stacked PR that says ``Closes #12`` reports 0. KEYWORD_ISSUES is the
workflow's own count: how many of the issues the body's closing keywords name exist in
this repository (``--references`` prints them, one ``owner/repo#n`` per line, for the
workflow to resolve). Either count above zero passes. When neither count could be
computed (both empty), the body is checked for a closing keyword instead. Bot authors
(``*[bot]``) are exempt: Dependabot cannot open issues.

Rule and rationale: .claude/rules/pr-issue-link.md.
"""

from __future__ import annotations

import os
import re
import sys

CLOSING_RE = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b:?\s+"
    r"(?:(?P<slug>[\w.-]+/[\w.-]+)#(?P<slug_number>\d+)"
    r"|#(?P<number>\d+)"
    r"|https://github\.com/(?P<url_slug>[\w.-]+/[\w.-]+)/issues/(?P<url_number>\d+))",
    re.IGNORECASE,
)


def closing_references(body: str, repository: str) -> list[str]:
    """The issues the body's closing keywords name, as ``owner/repo#n``, in order.

    A bare ``#n`` belongs to ``repository``. Duplicates are dropped.
    """
    seen: list[str] = []
    for match in CLOSING_RE.finditer(body):
        if match.group("number"):
            ref = f"{repository}#{match.group('number')}"
        elif match.group("slug"):
            ref = f"{match.group('slug')}#{match.group('slug_number')}"
        else:
            ref = f"{match.group('url_slug')}#{match.group('url_number')}"
        if ref not in seen:
            seen.append(ref)
    return seen


def _count(value: str) -> int | None:
    """The count an env var carries, or None when the step that fills it did not run."""
    return int(value) if value.strip() else None


def issue_link_error(body: str, author: str, linked: str, keyword_linked: str = "") -> str | None:
    """The failure message, or None when the PR is linked or exempt."""
    if author.endswith("[bot]"):
        return None
    github_count = _count(linked)
    keyword_count = _count(keyword_linked)
    if github_count is None and keyword_count is None:
        if CLOSING_RE.search(body):
            return None
    elif (github_count or 0) > 0 or (keyword_count or 0) > 0:
        return None
    return (
        "issue gate: this PR closes no GitHub issue. Every PR, fixes and releases included, "
        "must close the issue it resolves. Find one with `gh issue list --search <keywords>` "
        "or create it with `gh issue create`, then add `Closes #<n>` to the PR body (or link "
        "it from the PR sidebar) and re-run this check. `Refs #<n>` does not link, and a "
        "keyword naming an issue that does not exist links nothing. "
        "See .claude/rules/pr-issue-link.md."
    )


def main(argv: list[str]) -> int:
    body = os.environ.get("PR_BODY", "")
    if argv[1:] == ["--references"]:
        for ref in closing_references(body, os.environ.get("GITHUB_REPOSITORY", "")):
            print(ref)
        return 0
    error = issue_link_error(
        body,
        os.environ.get("PR_AUTHOR", ""),
        os.environ.get("LINKED_ISSUES", ""),
        os.environ.get("KEYWORD_ISSUES", ""),
    )
    if error:
        print(f"::error::{error}")
        return 1
    print("This PR closes a linked issue.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
