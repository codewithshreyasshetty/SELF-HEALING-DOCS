"""Phase 2.2 — Filter code changes down to the ones that could affect docs.

Skips: comment-only / docstring-only changes* that don't alter behavior
description, pure whitespace/formatting changes, and internal refactors
where the public signature is unchanged and the diff is inside a private
(`_prefixed`) helper. Keeps: signature changes, default-value changes,
added/removed functions or classes, and any change to a public
function/method's body (since behavior may have changed).

*Note: docstring changes ARE kept, since a docstring rewrite often means the
described behavior changed — better a false positive here than a missed doc
update; the LLM verification step in Phase 2.4 filters it out for real.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

from .diff_parser import CodeChange


@dataclass
class FilteredChange:
    change: CodeChange
    reason: str          # human-readable justification, for logs / PR comments
    category: str         # "signature" | "new" | "removed" | "behavior" | "docstring"


def _normalize_body(source: str) -> str | None:
    """Strip comments/docstrings/whitespace differences by round-tripping
    through the AST and comparing dumps (ignores comments implicitly, since
    `ast` never sees them; docstrings are handled separately below)."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    return ast.dump(tree, annotate_fields=True, include_attributes=False)


def _get_docstring_and_stripped(source: str) -> tuple[str, str | None]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return "", None
    node = tree.body[0] if tree.body else None
    doc = ast.get_docstring(node) if node else None
    if node and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        body = list(node.body)
        if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, (ast.Constant,)):
            body = body[1:]  # drop the docstring expression before comparing
        node.body = body
    return doc or "", ast.dump(tree, annotate_fields=True, include_attributes=False)


def is_meaningful(change: CodeChange) -> FilteredChange | None:
    old, new = change.old_chunk, change.new_chunk

    if old is None:
        return FilteredChange(change, f"New {new.kind} `{new.name}` added.", "new")
    if new is None:
        return FilteredChange(change, f"{old.kind.capitalize()} `{old.name}` was removed.", "removed")

    if old.signature.strip() != new.signature.strip():
        return FilteredChange(change, f"Signature changed: `{old.signature}` -> `{new.signature}`", "signature")

    old_doc, old_norm = _get_docstring_and_stripped(old.source)
    new_doc, new_norm = _get_docstring_and_stripped(new.source)

    if old_norm is None or new_norm is None:
        # unparsable, be conservative and flag it
        return FilteredChange(change, "Could not fully analyze the change; flagging to be safe.", "behavior")

    body_changed = old_norm != new_norm
    doc_changed = old_doc.strip() != new_doc.strip()

    if not body_changed and not doc_changed:
        return None  # whitespace/comment-only change inside the chunk

    if body_changed and not _is_private(new.name):
        return FilteredChange(change, f"Body of public {new.kind} `{new.name}` changed.", "behavior")

    if doc_changed:
        return FilteredChange(change, f"Docstring of `{new.name}` changed.", "docstring")

    return None  # private helper, body-only refactor, not doc-relevant


def _is_private(name: str) -> bool:
    leaf = name.split(".")[-1]
    return leaf.startswith("_")


def filter_changes(changes: list[CodeChange]) -> list[FilteredChange]:
    filtered = []
    for change in changes:
        result = is_meaningful(change)
        if result:
            filtered.append(result)
    return filtered
