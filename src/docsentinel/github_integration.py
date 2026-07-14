"""Phase 4.2 & 4.3 — Apply corrections via git, and talk to the GitHub API.

Auto-fixes are committed to a new branch and opened as a PR. Review-mode
corrections are left out of the PR and instead summarized in a comment on
the triggering PR, with links to the sections that need a human look.

Uses PyGithub. All repo mutation happens on disk first (so it's easy to
dry-run / test without a token) and is only pushed when `push=True`.
"""

from __future__ import annotations

import os
import subprocess
import textwrap
from dataclasses import dataclass

from .doc_repair import Correction
from .link_graph import LinkGraph


@dataclass
class PRResult:
    branch: str
    pr_url: str | None
    files_changed: list[str]


def apply_corrections_to_disk(repo_root: str, graph: LinkGraph, corrections: list[Correction]) -> list[str]:
    """Rewrite doc files on disk with the corrected section content.
    Returns the list of file paths touched."""
    by_file: dict[str, list[Correction]] = {}
    for c in corrections:
        file_path = graph.doc_sections[c.doc_section_id].file_path
        by_file.setdefault(file_path, []).append(c)

    touched = []
    for file_path, corrs in by_file.items():
        full_path = os.path.join(repo_root, file_path)
        with open(full_path, "r", encoding="utf-8") as f:
            text = f.read()
        for c in corrs:
            section = graph.doc_sections[c.doc_section_id]
            if section.content and section.content in text:
                text = text.replace(section.content, c.corrected_content, 1)
        with open(full_path, "w", encoding="utf-8") as f:
            f.write(text)
        touched.append(file_path)
    return touched


def _run(repo_root: str, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo_root, check=True, capture_output=True, text=True)


def open_auto_fix_pr(
    repo_root: str,
    graph: LinkGraph,
    corrections: list[Correction],
    base_branch: str,
    github_repo: str | None = None,  # "owner/name"
    github_token: str | None = None,
    push: bool = True,
) -> PRResult | None:
    auto = [c for c in corrections if c.mode == "auto_fix"]
    if not auto:
        return None

    branch = "docsentinel/auto-fix-docs"
    _run(repo_root, "checkout", "-b", branch)

    touched = apply_corrections_to_disk(repo_root, graph, auto)
    for f in touched:
        _run(repo_root, "add", f)

    body = _build_pr_body(auto)
    _run(repo_root, "commit", "-m", "docs: auto-fix stale documentation", "-m", body)

    pr_url = None
    if push and github_repo and github_token:
        _run(repo_root, "push", "-u", "origin", branch)
        pr_url = _create_pr(github_repo, github_token, branch, base_branch,
                             title="docs: auto-fix stale documentation", body=body)

    return PRResult(branch=branch, pr_url=pr_url, files_changed=touched)


def _build_pr_body(corrections: list[Correction]) -> str:
    lines = ["This PR was opened automatically by docsentinel because code changes",
             "made the following documentation sections inaccurate.\n"]
    for c in corrections:
        lines.append(f"- **{c.doc_section_id}**: {c.diagnosis}")
    return "\n".join(lines)


def _create_pr(github_repo: str, token: str, head: str, base: str, title: str, body: str) -> str:
    from github import Github  # PyGithub, optional dep imported lazily

    gh = Github(token)
    repo = gh.get_repo(github_repo)
    pr = repo.create_pull(title=title, body=body, head=head, base=base)
    return pr.html_url


def post_summary_comment(
    github_repo: str,
    github_token: str,
    pr_number: int,
    verified_accurate: int,
    auto_fixed: list[Correction],
    flagged: list[Correction],
    auto_fix_pr_url: str | None,
) -> str:
    """Phase 4.3 — post the 'Doc Check Results' summary comment on the PR."""
    lines = ["### 📄 Doc Check Results", ""]
    parts = []
    if verified_accurate:
        parts.append(f"{verified_accurate} section(s) verified accurate")
    if auto_fixed:
        link = f" ({auto_fix_pr_url})" if auto_fix_pr_url else ""
        parts.append(f"{len(auto_fixed)} auto-fixed{link}")
    if flagged:
        parts.append(f"{len(flagged)} flagged for review")
    lines.append(", ".join(parts) + ".")

    if flagged:
        lines.append("\n**Needs human review:**")
        for c in flagged:
            lines.append(f"- `{c.doc_section_id}` — {c.diagnosis}")

    body = "\n".join(lines)

    from github import Github

    gh = Github(github_token)
    repo = gh.get_repo(github_repo)
    issue = repo.get_issue(pr_number)  # PRs are issues in the GitHub API
    issue.create_comment(body)
    return body
