"""Phase 2.1 — Parse a git diff and map changed lines to code chunks.

Works against two checked-out versions of the repo (base + head), which is
how GitHub Actions exposes a PR (`actions/checkout` with `fetch-depth: 0`,
then `git diff <base_sha> <head_sha>`). Keeping it file-based (rather than
parsing raw diff text for line numbers) makes it robust to the vagaries of
diff hunk headers.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field

from .code_parser import CodeChunk, parse_file


@dataclass
class FileChange:
    file_path: str
    status: str                 # "added" | "modified" | "removed" | "renamed"
    changed_line_ranges: list[tuple[int, int]] = field(default_factory=list)  # in the NEW file


@dataclass
class CodeChange:
    chunk_id: str
    file_path: str
    old_chunk: CodeChunk | None
    new_chunk: CodeChunk | None

    @property
    def change_type(self) -> str:
        if self.old_chunk is None:
            return "added"
        if self.new_chunk is None:
            return "removed"
        return "modified"


def run_git_diff(repo_root: str, base_sha: str, head_sha: str) -> str:
    result = subprocess.run(
        ["git", "diff", "--unified=0", f"{base_sha}", f"{head_sha}", "--", "*.py"],
        cwd=repo_root, capture_output=True, text=True, check=True,
    )
    return result.stdout


def parse_unified_diff(diff_text: str) -> list[FileChange]:
    """Extract per-file changed line ranges (new-file line numbers) from a
    `git diff --unified=0` text blob, without any third-party dependency."""
    file_changes: dict[str, FileChange] = {}
    current_file: str | None = None

    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            path = line[4:].strip()
            if path == "/dev/null":
                current_file = None
                continue
            current_file = path[2:] if path.startswith("b/") else path
            file_changes.setdefault(current_file, FileChange(file_path=current_file, status="modified"))
        elif line.startswith("@@") and current_file:
            # @@ -old_start,old_len +new_start,new_len @@
            try:
                plus_part = line.split("+")[1].split("@@")[0].strip()
                if "," in plus_part:
                    start_s, len_s = plus_part.split(",")
                    start, length = int(start_s), int(len_s)
                else:
                    start, length = int(plus_part), 1
                if length == 0:
                    length = 1
                    start += 1  # pure deletion, anchor to nearest new line
                file_changes[current_file].changed_line_ranges.append((start, start + length - 1))
            except (IndexError, ValueError):
                continue

    return list(file_changes.values())


def get_changed_files_status(repo_root: str, base_sha: str, head_sha: str) -> dict[str, str]:
    result = subprocess.run(
        ["git", "diff", "--name-status", base_sha, head_sha, "--", "*.py"],
        cwd=repo_root, capture_output=True, text=True, check=True,
    )
    status_map = {"A": "added", "M": "modified", "D": "removed", "R": "renamed"}
    statuses = {}
    for line in result.stdout.splitlines():
        parts = line.split("\t")
        code, path = parts[0][0], parts[-1]
        statuses[path] = status_map.get(code, "modified")
    return statuses


def _file_at_revision(repo_root: str, sha: str, path: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", "show", f"{sha}:{path}"],
            cwd=repo_root, capture_output=True, text=True, check=True,
        )
        return result.stdout
    except subprocess.CalledProcessError:
        return None


def _ranges_overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start <= b_end and b_start <= a_end


def detect_code_changes(repo_root: str, base_sha: str, head_sha: str) -> list[CodeChange]:
    """Full Phase-2.1 pipeline: diff -> changed files -> changed chunks."""
    diff_text = run_git_diff(repo_root, base_sha, head_sha)
    file_changes = parse_unified_diff(diff_text)
    statuses = get_changed_files_status(repo_root, base_sha, head_sha)

    changes: list[CodeChange] = []
    for fc in file_changes:
        status = statuses.get(fc.file_path, fc.status)
        old_source = _file_at_revision(repo_root, base_sha, fc.file_path)
        new_source = _file_at_revision(repo_root, head_sha, fc.file_path)

        old_chunks = {c.chunk_id: c for c in parse_file(fc.file_path, old_source)} if old_source else {}
        new_chunks = {c.chunk_id: c for c in parse_file(fc.file_path, new_source)} if new_source else {}

        all_ids = set(old_chunks) | set(new_chunks)
        for chunk_id in all_ids:
            new_chunk = new_chunks.get(chunk_id)
            old_chunk = old_chunks.get(chunk_id)

            if new_chunk is None or old_chunk is None:
                changes.append(CodeChange(chunk_id=chunk_id, file_path=fc.file_path,
                                           old_chunk=old_chunk, new_chunk=new_chunk))
                continue

            # only report as "changed" if a diff hunk actually overlaps this chunk
            touched = any(
                _ranges_overlap(new_chunk.lineno, new_chunk.end_lineno, r_start, r_end)
                for r_start, r_end in fc.changed_line_ranges
            )
            if touched and old_chunk.content_hash != new_chunk.content_hash:
                changes.append(CodeChange(chunk_id=chunk_id, file_path=fc.file_path,
                                           old_chunk=old_chunk, new_chunk=new_chunk))

    return changes
