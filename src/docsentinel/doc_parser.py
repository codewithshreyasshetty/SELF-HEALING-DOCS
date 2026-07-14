"""Phase 1.2 — Parse Markdown documentation into sections by heading.

Each DocSection carries a heading path ("Configuration > Environment
Variables"), its raw content, and any code identifiers it references
(function/class/method names, CLI flags, config keys) found via regex.
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, field


HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$", re.MULTILINE)

# Matches things that look like identifiers: `snake_case`, `CamelCase`,
# `dotted.names`, `--cli-flags`, inside backticks or plain prose.
CODE_REF_RE = re.compile(
    r"`([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)`"
    r"|`(--[a-z][a-z0-9-]*)`"
)


@dataclass
class DocSection:
    section_id: str        # stable id: "file.md::Heading > Subheading"
    file_path: str
    heading_path: str
    level: int
    content: str
    code_refs: list[str] = field(default_factory=list)
    content_hash: str = field(default="")

    def __post_init__(self):
        if not self.content_hash:
            self.content_hash = hashlib.sha256(self.content.encode("utf-8")).hexdigest()[:16]


def _extract_refs(text: str) -> list[str]:
    refs = set()
    for m in CODE_REF_RE.finditer(text):
        ref = m.group(1) or m.group(2)
        if ref:
            refs.add(ref)
    return sorted(refs)


def parse_markdown(file_path: str, source: str | None = None) -> list[DocSection]:
    if source is None:
        with open(file_path, "r", encoding="utf-8") as f:
            source = f.read()

    matches = list(HEADING_RE.finditer(source))
    if not matches:
        return []

    sections: list[DocSection] = []
    # stack of (level, heading_text) to build heading paths
    stack: list[tuple[int, str]] = []

    for i, m in enumerate(matches):
        level = len(m.group(1))
        heading = m.group(2).strip()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(source)
        content = source[start:end].strip()

        # maintain heading breadcrumb
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, heading))
        heading_path = " > ".join(h for _, h in stack)

        section_id = f"{file_path}::{heading_path}"
        sections.append(DocSection(
            section_id=section_id,
            file_path=file_path,
            heading_path=heading_path,
            level=level,
            content=content,
            code_refs=_extract_refs(heading + "\n" + content),
        ))

    return sections


def iter_markdown_files(root: str, exclude_dirs=(".git", "node_modules", "__pycache__", ".venv", "venv")):
    exclude_dirs = set(exclude_dirs)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in exclude_dirs]
        for fname in filenames:
            if fname.lower().endswith((".md", ".mdx")):
                yield os.path.join(dirpath, fname)


def parse_docs(root: str) -> dict[str, DocSection]:
    index: dict[str, DocSection] = {}
    for file_path in iter_markdown_files(root):
        rel_path = os.path.relpath(file_path, root)
        for section in parse_markdown(file_path):
            section.section_id = section.section_id.replace(file_path, rel_path, 1)
            section.file_path = rel_path
            index[section.section_id] = section
    return index
