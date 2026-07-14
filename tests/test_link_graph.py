import os

from docsentinel.embeddings import HashingEmbedder
from docsentinel.link_graph import build_link_graph

FIXTURE_REPO = os.path.join(os.path.dirname(__file__), "..", "examples", "sample_repo")


def test_build_link_graph_links_via_name_match():
    graph = build_link_graph(FIXTURE_REPO, embedder=HashingEmbedder())

    func_id = "src/payments.py::process_payment"
    method_id = "src/payments.py::Order.cancel"
    assert func_id in graph.code_chunks
    assert method_id in graph.code_chunks

    linked_docs_for_func = graph.doc_sections_for(func_id)
    assert any("Charging a customer" in d for d in linked_docs_for_func)

    linked_docs_for_method = graph.doc_sections_for(method_id)
    assert any("Cancelling an order" in d for d in linked_docs_for_method)


def test_link_graph_round_trips_through_json(tmp_path):
    graph = build_link_graph(FIXTURE_REPO, embedder=HashingEmbedder())
    out = tmp_path / "graph.json"
    graph.save(str(out))

    from docsentinel.link_graph import LinkGraph
    reloaded = LinkGraph.load(str(out))

    assert set(reloaded.code_chunks.keys()) == set(graph.code_chunks.keys())
    assert set(reloaded.doc_sections.keys()) == set(graph.doc_sections.keys())
    assert len(reloaded.links) == len(graph.links)
