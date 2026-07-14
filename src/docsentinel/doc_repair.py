"""Phase 3 — Generate, validate, and route corrections for stale doc sections.

For each confirmed-stale section: ask the LLM to rewrite only the stale
parts (preserving style/tone/structure), then run a second LLM pass as a
quality gate. The confidence + validation result decide the correction mode:
  - "auto_fix": high-confidence, validated -> apply directly, open a PR
  - "review":   everything else -> draft with TODO markers, ask a human
"""

from __future__ import annotations

from dataclasses import dataclass

from .link_graph import LinkGraph
from .llm_client import LLMClient
from .staleness_checker import StalenessVerdict

REPAIR_SYSTEM_PROMPT = """You are a technical writer fixing stale \
documentation. You will get the current doc section, the new code it \
should describe, and a diagnosis of what's wrong. Rewrite ONLY the stale \
parts; preserve wording, tone, structure, and any still-accurate content \
exactly as-is. Respond ONLY with a JSON object (no prose, no fences):

{"corrected_content": "the full corrected section body, same format as input"}"""

VALIDATE_SYSTEM_PROMPT = """You are a strict technical editor doing final \
QA on a documentation fix. You'll get the new code, the original doc \
section, and the proposed correction. Check: (1) does the correction \
accurately describe the new code, (2) did it preserve parts that were \
already correct, (3) is the writing style consistent with the original. \
Respond ONLY with JSON (no prose, no fences):

{"valid": true | false, "issues": "description of any problems, or empty string"}"""

# Simple + low-risk changes get auto-fixed; everything else goes to a human.
AUTO_FIX_CATEGORIES = {"signature", "docstring"}
AUTO_FIX_CONFIDENCE = {"high"}


@dataclass
class Correction:
    doc_section_id: str
    original_content: str
    corrected_content: str
    mode: str              # "auto_fix" | "review"
    validated: bool
    validation_notes: str
    diagnosis: str


def _draft_with_todo(corrected: str, diagnosis: str) -> str:
    return f"<!-- TODO(docsentinel): please review — {diagnosis} -->\n{corrected}"


def generate_correction(graph: LinkGraph, verdict: StalenessVerdict, llm: LLMClient) -> Correction:
    section = graph.doc_sections[verdict.doc_section_id]
    change = verdict.filtered_change.change
    new_src = change.new_chunk.source if change.new_chunk else "(this code was removed)"

    user_prompt = f"""CURRENT DOC SECTION ("{section.heading_path}"):
```
{section.content}
```

NEW CODE:
```
{new_src}
```

DIAGNOSIS: {verdict.explanation}"""

    try:
        result = llm.complete_json(REPAIR_SYSTEM_PROMPT, user_prompt, max_tokens=1024)
        corrected = result.get("corrected_content", section.content)
    except Exception as e:
        corrected = section.content
        verdict.explanation += f" (correction generation failed: {e})"

    validated, notes = validate_correction(section.content, corrected, new_src, verdict, llm)

    is_simple = verdict.filtered_change.category in AUTO_FIX_CATEGORIES
    is_confident = verdict.confidence in AUTO_FIX_CONFIDENCE
    mode = "auto_fix" if (is_simple and is_confident and validated) else "review"

    final_content = corrected if mode == "auto_fix" else _draft_with_todo(corrected, verdict.explanation)

    return Correction(
        doc_section_id=verdict.doc_section_id,
        original_content=section.content,
        corrected_content=final_content,
        mode=mode,
        validated=validated,
        validation_notes=notes,
        diagnosis=verdict.explanation,
    )


def validate_correction(original: str, corrected: str, new_src: str, verdict: StalenessVerdict, llm: LLMClient) -> tuple[bool, str]:
    user_prompt = f"""NEW CODE:
```
{new_src}
```

ORIGINAL DOC SECTION:
```
{original}
```

PROPOSED CORRECTION:
```
{corrected}
```"""
    try:
        result = llm.complete_json(VALIDATE_SYSTEM_PROMPT, user_prompt, max_tokens=256)
        return bool(result.get("valid", False)), result.get("issues", "")
    except Exception as e:
        return False, f"Validation call failed: {e}"


def generate_corrections(graph: LinkGraph, verdicts: list[StalenessVerdict], llm: LLMClient) -> list[Correction]:
    return [generate_correction(graph, v, llm) for v in verdicts]
