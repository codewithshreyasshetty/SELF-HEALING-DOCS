# docsentinel — Self-Healing Technical Documentation

A GitHub Action that watches your Python codebase, detects when a code
change makes your Markdown docs inaccurate, verifies the staleness with an
LLM, and either opens a PR with the fix or flags it for human review — all
inside your normal PR workflow.

```
Doc Check Results: 3 sections verified accurate, 1 auto-fixed (see PR #42), 2 flagged for review.
```

## How it works

```
┌─────────────┐   ┌──────────────┐   ┌───────────────┐   ┌────────────────┐
│ code_parser  │   │  doc_parser  │   │  diff_parser  │   │ change_filter  │
│ (AST chunks) │   │ (MD sections)│   │  (git diff)   │   │ (meaningful?)  │
└──────┬───────┘   └──────┬───────┘   └──────┬────────┘   └───────┬────────┘
       │                  │                   │                   │
       └────────┬─────────┘                   └─────────┬─────────┘
                 ▼                                       ▼
          link_graph.py                          detect changed chunks
     (name-match + embedding                             │
        similarity linking)                               │
                 └──────────────────┬────────────────────┘
                                     ▼
                          staleness_checker.py
                     (LLM verifies each "suspect" section)
                                     │
                                     ▼
                            doc_repair.py
              (generate correction, validate, choose mode)
                                     │
                     ┌───────────────┴───────────────┐
                     ▼                                ▼
              auto_fix -> open PR             review -> PR comment
```

1. **`code_parser.py`** walks the repo's Python files with `ast` and extracts
   functions, classes, and methods into `CodeChunk`s, each with a stable ID
   (`path.py::Class.method`).
2. **`doc_parser.py`** splits every Markdown file into `DocSection`s by
   heading, extracting any code identifiers each section mentions.
3. **`link_graph.py`** links doc sections to code chunks two ways: exact
   name matches (fast, precise) and embedding cosine-similarity (catches
   sections that describe code without naming it exactly). The graph
   persists to JSON so later runs don't need to re-embed the whole repo.
4. **`diff_parser.py`** parses `git diff` between a PR's base and head SHA
   and maps changed line ranges to the specific `CodeChunk`s they touch.
5. **`change_filter.py`** throws out changes that can't affect docs —
   whitespace, comments, private-helper refactors — and keeps signature
   changes, added/removed functions, and public-body behavior changes.
6. **`staleness_checker.py`** takes each meaningful change, finds its linked
   doc sections via the link graph ("suspects"), and asks an LLM to verify
   whether the doc is actually now wrong.
7. **`doc_repair.py`** generates a targeted correction for each confirmed-
   stale section, validates it with a second LLM pass, and decides
   `auto_fix` (simple, high-confidence, validated) vs `review` (everything
   else, drafted with a `TODO` marker).
8. **`github_integration.py`** applies `auto_fix` corrections on a new
   branch and opens a PR; posts a `Doc Check Results` summary comment
   listing what was verified, fixed, and flagged.

## Quick start (as a consumer)

```yaml
# .github/workflows/doc-check.yml
on:
  pull_request:
    paths: ["**/*.py", "**/*.md"]
permissions:
  contents: write
  pull-requests: write
jobs:
  doc-check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with: { fetch-depth: 0 }
      - uses: your-org/self-healing-docs@v1
        with:
          llm-provider: anthropic
          llm-api-key: ${{ secrets.ANTHROPIC_API_KEY }}
```

See `action.yml` for all inputs/outputs.

## Running locally

```bash
pip install -e ".[llm,dev]"
export ANTHROPIC_API_KEY=sk-...

python -m docsentinel.main \
  --repo /path/to/target/repo \
  --base <base_sha> --head <head_sha> \
  --dry-run
```

`--dry-run` prints the results without opening a PR or posting a comment —
use it to sanity-check on a real repo before wiring up the full Action.

### Try it on the bundled sample repo

`examples/sample_repo` has a tiny Python module + matching docs you can use
to see the pipeline work end-to-end without any external repo:

```bash
cp -r examples/sample_repo /tmp/demo && cd /tmp/demo
git init -q && git add . && git commit -qm init
BASE=$(git rev-parse HEAD)
# edit src/payments.py: add a new parameter to process_payment(), commit
git add . && git commit -qm "add param"
HEAD=$(git rev-parse HEAD)
cd - && python -m docsentinel.main --repo /tmp/demo --base $BASE --head $HEAD --dry-run
```

## Running the test suite

The core pipeline (parsing, linking, diffing, filtering) is fully covered
without any API key, using a dependency-free `HashingEmbedder` and a
`FakeLLMClient` you can script with canned responses:

```bash
pip install -e ".[dev]"
PYTHONPATH=src pytest tests/ -v
```

## Measuring accuracy (Phase 5)

Point `--repo` at a fork of a well-documented project (FastAPI, Pydantic,
etc.), deliberately make a handful of doc-breaking changes, run with
`--dry-run`, and record:

| Metric | Definition |
|---|---|
| True positives | Stale docs correctly identified |
| False positives | Accurate docs incorrectly flagged |
| False negatives | Actual staleness missed entirely |
| Correction quality | Was the auto-generated fix actually correct? |

Track these in a table in your fork's README — it's the single most
convincing piece of evidence in a portfolio review that this isn't just a
demo, it actually works.

## Publishing to the GitHub Marketplace

1. Push this repo to GitHub, tag a release (`v1.0.0`).
2. On the release page, check "Publish this Action to the GitHub
   Marketplace" and pick a primary category (`Documentation`).
3. Point consumers at `your-org/self-healing-docs@v1`.

## Current scope / limitations

- Code parsing covers **Python** via `ast`. Extending to TypeScript would
  mean swapping `code_parser.py`'s backend for a `tree-sitter` grammar
  while keeping the same `CodeChunk` interface — the rest of the pipeline
  is language-agnostic.
- Auto-fix is intentionally conservative: only `signature` and `docstring`
  category changes with `high` confidence and a passing validation pass are
  auto-merged. Everything else is a review-flagged draft.
- The default `HashingEmbedder` is for offline/dev use; set `OPENAI_API_KEY`
  to use real `text-embedding-3-small` embeddings in production.

## Repo layout

```
src/docsentinel/
  code_parser.py        code -> chunks
  doc_parser.py          docs -> sections
  embeddings.py          pluggable embedding backends
  link_graph.py           code<->docs linking + persistence
  diff_parser.py          git diff -> changed chunks
  change_filter.py        meaningful-change classification
  llm_client.py            pluggable LLM backends
  staleness_checker.py     LLM verification
  doc_repair.py            correction generation + validation
  github_integration.py    PRs + PR comments
  main.py                  orchestrator / Action entrypoint
tests/                    pytest suite, no API key required
examples/sample_repo/     tiny fixture repo for local runs
action.yml, Dockerfile, entrypoint.sh   GitHub Action packaging
```
