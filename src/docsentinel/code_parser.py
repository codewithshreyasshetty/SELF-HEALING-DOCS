"""Phase 1.1 — Parse a codebase into semantic chunks.

Each chunk represents one "unit" a doc might describe: a function, a class,
or a method. Chunks get a stable identifier (`path/to/file.py::ClassName.method`)
so they survive across commits as long as the name doesn't change.
"""

from __future__ import annotations

import ast
import hashlib
import os
from dataclasses import dataclass, field
from typing import Iterable


PYTHON_EXTENSIONS = {".py"}


@dataclass
class CodeChunk:
    chunk_id: str          # stable id: "file.py::func_or_Class.method"
    kind: str              # "function" | "class" | "method"
    name: str
    file_path: str
    lineno: int
    end_lineno: int
    signature: str
    docstring: str
    source: str
    content_hash: str = field(default="")

    def __post_init__(self):
        if not self.content_hash:
            self.content_hash = hashlib.sha256(self.source.encode("utf-8")).hexdigest()[:16]


def _get_signature(node: ast.AST, src_lines: list[str]) -> str:
    """Reconstruct the def/class line(s) up to the colon, without the body."""
    start = node.lineno - 1
    end = node.body[0].lineno - 1 if node.body else node.lineno
    header = "\n".join(src_lines[start:end]).rstrip()
    if header.endswith(":"):
        header = header[:-1]
    return header.strip()


def _get_source(node: ast.AST, src_lines: list[str]) -> str:
    start = node.lineno - 1
    end = getattr(node, "end_lineno", node.lineno)
    return "\n".join(src_lines[start:end])


def parse_file(file_path: str, source: str | None = None) -> list[CodeChunk]:
    """Parse a single Python file into CodeChunks (functions, classes, methods)."""
    if source is None:
        with open(file_path, "r", encoding="utf-8") as f:
            source = f.read()

    try:
        tree = ast.parse(source, filename=file_path)
    except SyntaxError:
        return []

    src_lines = source.splitlines()
    chunks: list[CodeChunk] = []

    def visit_class(node: ast.ClassDef):
        chunk_id = f"{file_path}::{node.name}"
        chunks.append(CodeChunk(
            chunk_id=chunk_id,
            kind="class",
            name=node.name,
            file_path=file_path,
            lineno=node.lineno,
            end_lineno=getattr(node, "end_lineno", node.lineno),
            signature=_get_signature(node, src_lines),
            docstring=ast.get_docstring(node) or "",
            source=_get_source(node, src_lines),
        ))
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                method_id = f"{file_path}::{node.name}.{item.name}"
                chunks.append(CodeChunk(
                    chunk_id=method_id,
                    kind="method",
                    name=f"{node.name}.{item.name}",
                    file_path=file_path,
                    lineno=item.lineno,
                    end_lineno=getattr(item, "end_lineno", item.lineno),
                    signature=_get_signature(item, src_lines),
                    docstring=ast.get_docstring(item) or "",
                    source=_get_source(item, src_lines),
                ))

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            visit_class(node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            chunk_id = f"{file_path}::{node.name}"
            chunks.append(CodeChunk(
                chunk_id=chunk_id,
                kind="function",
                name=node.name,
                file_path=file_path,
                lineno=node.lineno,
                end_lineno=getattr(node, "end_lineno", node.lineno),
                signature=_get_signature(node, src_lines),
                docstring=ast.get_docstring(node) or "",
                source=_get_source(node, src_lines),
            ))

    return chunks


def iter_python_files(root: str, exclude_dirs: Iterable[str] = (".git", "node_modules", "__pycache__", ".venv", "venv")) -> Iterable[str]:
    exclude_dirs = set(exclude_dirs)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in exclude_dirs]
        for fname in filenames:
            if os.path.splitext(fname)[1] in PYTHON_EXTENSIONS:
                yield os.path.join(dirpath, fname)


def parse_codebase(root: str) -> dict[str, CodeChunk]:
    """Parse an entire repo and return {chunk_id: CodeChunk}."""
    index: dict[str, CodeChunk] = {}
    for file_path in iter_python_files(root):
        rel_path = os.path.relpath(file_path, root)
        for chunk in parse_file(file_path):
            # store with repo-relative path so ids are stable across clones
            chunk.chunk_id = chunk.chunk_id.replace(file_path, rel_path, 1)
            chunk.file_path = rel_path
            index[chunk.chunk_id] = chunk
    return index
