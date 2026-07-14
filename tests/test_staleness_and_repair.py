import json
import os

from docsentinel.change_filter import filter_changes
from docsentinel.diff_parser import CodeChange
from docsentinel.doc_repair import generate_corrections
from docsentinel.embeddings import HashingEmbedder
from docsentinel.link_graph import build_link_graph
from docsentinel.llm_client import FakeLLMClient
from docsentinel.staleness_checker import find_suspects, verify_staleness
from docsentinel.code_parser import parse_file

FIXTURE_REPO = os.path.join(os.path.dirname(__file__), "..", "examples", "sample_repo")


def _make_signature_change():
    old = {c.chunk_id: c for c in parse_file(
        "src/payments.py",
        'def process_payment(amount, currency="USD"):\n    """Charge a payment."""\n    return {"amount": amount}\n',
    )}["src/payments.py::process_payment"]
    new = {c.chunk_id: c for c in parse_file(
        "src/payments.py",
        'def process_payment(amount, currency="USD", customer_id=None):\n    """Charge a payment."""\n    return {"amount": amount}\n',
    )}["src/payments.py::process_payment"]
    return CodeChange(chunk_id=old.chunk_id, file_path="src/payments.py", old_chunk=old, new_chunk=new)


def test_verify_staleness_marks_stale_from_llm_response():
    graph = build_link_graph(FIXTURE_REPO, embedder=HashingEmbedder())
    change = _make_signature_change()
    filtered = filter_changes([change])
    suspects = find_suspects(graph, filtered)
    assert suspects, "expected the doc section to be linked by name match"

    fake_llm = FakeLLMClient(responder=lambda system, user: json.dumps({
        "is_stale": True, "confidence": "high", "explanation": "missing customer_id param"
    }))
    verdicts = verify_staleness(graph, suspects, fake_llm)

    assert len(verdicts) == 1
    assert verdicts[0].confidence == "high"


def test_verify_staleness_drops_non_stale_verdicts():
    graph = build_link_graph(FIXTURE_REPO, embedder=HashingEmbedder())
    change = _make_signature_change()
    filtered = filter_changes([change])
    suspects = find_suspects(graph, filtered)

    fake_llm = FakeLLMClient(responder=lambda system, user: json.dumps({"is_stale": False}))
    verdicts = verify_staleness(graph, suspects, fake_llm)

    assert verdicts == []


def test_generate_corrections_auto_fixes_high_confidence_signature_change():
    graph = build_link_graph(FIXTURE_REPO, embedder=HashingEmbedder())
    change = _make_signature_change()
    filtered = filter_changes([change])
    suspects = find_suspects(graph, filtered)

    verify_llm = FakeLLMClient(responder=lambda system, user: json.dumps({
        "is_stale": True, "confidence": "high", "explanation": "missing customer_id param"
    }))
    verdicts = verify_staleness(graph, suspects, verify_llm)

    def repair_responder(system, user):
        if "corrected_content" in system:
            return json.dumps({"corrected_content": "Use `process_payment` with amount, currency, customer_id."})
        return json.dumps({"valid": True, "issues": ""})

    repair_llm = FakeLLMClient(responder=repair_responder)
    corrections = generate_corrections(graph, verdicts, repair_llm)

    assert len(corrections) == 1
    assert corrections[0].mode == "auto_fix"
    assert corrections[0].validated is True
