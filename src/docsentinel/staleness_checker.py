"""Phase 2.3 & 2.4 — Find "suspect" doc sections and verify staleness with an LLM.

Suspects come from the link graph: for every meaningful code change, the doc
sections linked to that code chunk. The LLM then gets old code, new code, and
the doc content, and returns a structured verdict — this is what filters out
false positives from the heuristic/embedding linking stage.
"""

from __future__ import annotations

from dataclasses import dataclass

from .change_filter import FilteredChange
from .link_graph import LinkGraph
from .llm_client import LLMClient

SYSTEM_PROMPT = """You are a meticulous technical writer reviewing whether \
documentation is still accurate after a code change. You will be given the \
old code, the new code, and a documentation section that may describe that \
code. Respond ONLY with a JSON object (no prose, no markdown fences):

{
  "is_stale": true | false,
  "confidence": "high" | "medium" | "low",
  "explanation": "specific description of what's wrong, or empty string if not stale"
}

"is_stale" should be true only if the documentation would mislead or \
mis-instruct a reader given the new code. Formatting differences, \
unrelated content, or content the code change doesn't touch should NOT be \
flagged as stale."""


@dataclass
class SuspectSection:
    doc_section_id: str
    filtered_change: FilteredChange


@dataclass
class StalenessVerdict:
    doc_section_id: str
    chunk_id: str
    is_stale: bool
    confidence: str
    explanation: str
    filtered_change: FilteredChange


def find_suspects(graph: LinkGraph, filtered_changes: list[FilteredChange]) -> list[SuspectSection]:
    suspects: list[SuspectSection] = []
    for fc in filtered_changes:
        for doc_section_id in graph.doc_sections_for(fc.change.chunk_id):
            suspects.append(SuspectSection(doc_section_id=doc_section_id, filtered_change=fc))
    return suspects


def _build_user_prompt(graph: LinkGraph, suspect: SuspectSection) -> str:
    change = suspect.filtered_change.change
    section = graph.doc_sections[suspect.doc_section_id]
    old_src = change.old_chunk.source if change.old_chunk else "(did not exist)"
    new_src = change.new_chunk.source if change.new_chunk else "(removed)"
    return f"""OLD CODE:
```
{old_src}
```

NEW CODE:
```
{new_src}
```

CHANGE SUMMARY: {suspect.filtered_change.reason}

DOCUMENTATION SECTION ("{section.heading_path}"):
```
{section.content}
```"""


def verify_staleness(graph: LinkGraph, suspects: list[SuspectSection], llm: LLMClient) -> list[StalenessVerdict]:
    verdicts: list[StalenessVerdict] = []
    for suspect in suspects:
        user_prompt = _build_user_prompt(graph, suspect)
        try:
            result = llm.complete_json(SYSTEM_PROMPT, user_prompt, max_tokens=512)
        except Exception as e:
            # be conservative: an LLM/parse failure surfaces as a low-confidence
            # flag for human review rather than silently dropping the suspect
            result = {"is_stale": True, "confidence": "low", "explanation": f"Verification failed: {e}"}

        verdicts.append(StalenessVerdict(
            doc_section_id=suspect.doc_section_id,
            chunk_id=suspect.filtered_change.change.chunk_id,
            is_stale=bool(result.get("is_stale", False)),
            confidence=result.get("confidence", "low"),
            explanation=result.get("explanation", ""),
            filtered_change=suspect.filtered_change,
        ))
    return [v for v in verdicts if v.is_stale]
