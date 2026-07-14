"""Entrypoint used by the Docker Action (see action.yml + Dockerfile).

Reads its configuration from environment variables (the convention GitHub
Actions uses for `inputs`), runs the full pipeline, and writes step outputs.
Also usable directly as a CLI for local testing:

    python -m docsentinel.main --repo . --base main --head HEAD --dry-run
"""

from __future__ import annotations

import argparse
import os
import sys

from .change_filter import filter_changes
from .diff_parser import detect_code_changes
from .doc_repair import generate_corrections
from .embeddings import get_default_embedder
from .github_integration import open_auto_fix_pr, post_summary_comment
from .link_graph import build_link_graph
from .llm_client import get_default_client
from .staleness_checker import find_suspects, verify_staleness


def run(
    repo_root: str,
    base_sha: str,
    head_sha: str,
    llm=None,
    embedder=None,
    github_repo: str | None = None,
    github_token: str | None = None,
    pr_number: int | None = None,
    dry_run: bool = False,
) -> dict:
    llm = llm or get_default_client()
    embedder = embedder or get_default_embedder()

    graph = build_link_graph(repo_root, embedder=embedder)

    changes = detect_code_changes(repo_root, base_sha, head_sha)
    filtered = filter_changes(changes)

    suspects = find_suspects(graph, filtered)
    suspect_section_ids = {s.doc_section_id for s in suspects}

    verdicts = verify_staleness(graph, suspects, llm)
    stale_section_ids = {v.doc_section_id for v in verdicts}
    verified_accurate = len(suspect_section_ids - stale_section_ids)

    corrections = generate_corrections(graph, verdicts, llm)
    auto_fixed = [c for c in corrections if c.mode == "auto_fix"]
    flagged = [c for c in corrections if c.mode == "review"]

    pr_result = None
    if not dry_run and auto_fixed:
        pr_result = open_auto_fix_pr(
            repo_root, graph, corrections, base_branch=base_sha,
            github_repo=github_repo, github_token=github_token,
            push=bool(github_repo and github_token),
        )

    if not dry_run and github_repo and github_token and pr_number:
        post_summary_comment(
            github_repo, github_token, pr_number,
            verified_accurate=verified_accurate,
            auto_fixed=auto_fixed, flagged=flagged,
            auto_fix_pr_url=pr_result.pr_url if pr_result else None,
        )

    return {
        "changes_detected": len(changes),
        "meaningful_changes": len(filtered),
        "suspects": len(suspects),
        "verified_accurate": verified_accurate,
        "auto_fixed": len(auto_fixed),
        "flagged_for_review": len(flagged),
        "auto_fix_pr_url": pr_result.pr_url if pr_result else None,
        "corrections": corrections,
    }


def _write_github_outputs(result: dict) -> None:
    out_path = os.environ.get("GITHUB_OUTPUT")
    if not out_path:
        return
    with open(out_path, "a", encoding="utf-8") as f:
        f.write(f"stale_sections_found={result['flagged_for_review'] + result['auto_fixed']}\n")
        f.write(f"auto_fixed={result['auto_fixed']}\n")
        f.write(f"flagged_for_review={result['flagged_for_review']}\n")
        f.write(f"auto_fix_pr_url={result.get('auto_fix_pr_url') or ''}\n")


def cli() -> int:
    parser = argparse.ArgumentParser(description="docsentinel: self-healing technical documentation")
    parser.add_argument("--repo", default=os.environ.get("GITHUB_WORKSPACE", "."))
    parser.add_argument("--base", default=os.environ.get("DOCSENTINEL_BASE_SHA"))
    parser.add_argument("--head", default=os.environ.get("DOCSENTINEL_HEAD_SHA", "HEAD"))
    parser.add_argument("--github-repo", default=os.environ.get("GITHUB_REPOSITORY"))
    parser.add_argument("--github-token", default=os.environ.get("GITHUB_TOKEN"))
    parser.add_argument("--pr-number", type=int, default=_env_int("DOCSENTINEL_PR_NUMBER"))
    parser.add_argument("--dry-run", action="store_true", default=os.environ.get("DOCSENTINEL_DRY_RUN") == "true")
    args = parser.parse_args()

    if not args.base:
        print("error: --base (or DOCSENTINEL_BASE_SHA) is required", file=sys.stderr)
        return 2

    result = run(
        repo_root=args.repo, base_sha=args.base, head_sha=args.head,
        github_repo=args.github_repo, github_token=args.github_token,
        pr_number=args.pr_number, dry_run=args.dry_run,
    )

    print(f"Doc Check Results: {result['verified_accurate']} verified accurate, "
          f"{result['auto_fixed']} auto-fixed, {result['flagged_for_review']} flagged for review.")
    for c in result["corrections"]:
        print(f"  [{c.mode}] {c.doc_section_id}: {c.diagnosis}")

    _write_github_outputs(result)
    return 0


def _env_int(name: str) -> int | None:
    val = os.environ.get(name)
    return int(val) if val else None


if __name__ == "__main__":
    sys.exit(cli())
