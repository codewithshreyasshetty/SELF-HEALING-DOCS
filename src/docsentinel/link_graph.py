"""Phase 1.3 & 1.4 — Build and persist the code<->docs link graph.

Two link sources are combined:
  1. Heuristic name matching: a doc section mentions a code identifier
     (function/class/method name or `--cli-flag`) that exists in the index.
  2. Embedding similarity: cosine similarity between a doc section's text
     and a code chunk's (signature + docstring) above a threshold.

The result is persisted as JSON so subsequent runs (e.g. on a PR) can query
"which doc sections are linked to this changed function?" without
re-embedding the whole repo.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

from .code_parser import CodeChunk, parse_codebase
from .doc_parser import DocSection, parse_docs
from .embeddings import Embedder, cosine_similarity, get_default_embedder

DEFAULT_SIMILARITY_THRESHOLD = 0.72


@dataclass
class Link:
    doc_section_id: str
    code_chunk_id: str
    method: str          # "name_match" | "embedding"
    score: float = 1.0


@dataclass
class LinkGraph:
    code_chunks: dict[str, CodeChunk]
    doc_sections: dict[str, DocSection]
    links: list[Link] = field(default_factory=list)

    def doc_sections_for(self, code_chunk_id: str) -> list[str]:
        return [l.doc_section_id for l in self.links if l.code_chunk_id == code_chunk_id]

    def code_chunks_for(self, doc_section_id: str) -> list[str]:
        return [l.code_chunk_id for l in self.links if l.doc_section_id == doc_section_id]

    def to_json(self) -> dict:
        return {
            "code_chunks": {k: asdict(v) for k, v in self.code_chunks.items()},
            "doc_sections": {k: asdict(v) for k, v in self.doc_sections.items()},
            "links": [asdict(l) for l in self.links],
        }

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_json(), f, indent=2)

    @classmethod
    def load(cls, path: str) -> "LinkGraph":
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        code_chunks = {k: CodeChunk(**v) for k, v in data["code_chunks"].items()}
        doc_sections = {k: DocSection(**v) for k, v in data["doc_sections"].items()}
        links = [Link(**l) for l in data["links"]]
        return cls(code_chunks=code_chunks, doc_sections=doc_sections, links=links)


def _name_match_links(code_chunks: dict[str, CodeChunk], doc_sections: dict[str, DocSection]) -> list[Link]:
    # map bare name (e.g. "process_payment" or "Order.cancel") -> chunk id
    name_to_chunk: dict[str, str] = {}
    for chunk_id, chunk in code_chunks.items():
        name_to_chunk[chunk.name] = chunk_id
        # also allow matching just the last segment ("cancel" -> "Order.cancel")
        if "." in chunk.name:
            name_to_chunk.setdefault(chunk.name.split(".")[-1], chunk_id)

    links = []
    for section_id, section in doc_sections.items():
        for ref in section.code_refs:
            chunk_id = name_to_chunk.get(ref) or name_to_chunk.get(ref.lstrip("-").replace("-", "_"))
            if chunk_id:
                links.append(Link(doc_section_id=section_id, code_chunk_id=chunk_id, method="name_match", score=1.0))
    return links


def _embedding_links(
    code_chunks: dict[str, CodeChunk],
    doc_sections: dict[str, DocSection],
    embedder: Embedder,
    threshold: float,
) -> list[Link]:
    if not code_chunks or not doc_sections:
        return []

    chunk_ids = list(code_chunks.keys())
    section_ids = list(doc_sections.keys())

    chunk_texts = [f"{code_chunks[cid].signature}\n{code_chunks[cid].docstring}" for cid in chunk_ids]
    section_texts = [f"{doc_sections[sid].heading_path}\n{doc_sections[sid].content}" for sid in section_ids]

    chunk_vecs = embedder.embed(chunk_texts)
    section_vecs = embedder.embed(section_texts)

    links = []
    for sid, svec in zip(section_ids, section_vecs):
        for cid, cvec in zip(chunk_ids, chunk_vecs):
            score = cosine_similarity(svec, cvec)
            if score >= threshold:
                links.append(Link(doc_section_id=sid, code_chunk_id=cid, method="embedding", score=round(score, 4)))
    return links


def build_link_graph(
    repo_root: str,
    embedder: Embedder | None = None,
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
) -> LinkGraph:
    embedder = embedder or get_default_embedder()
    code_chunks = parse_codebase(repo_root)
    doc_sections = parse_docs(repo_root)

    links = _name_match_links(code_chunks, doc_sections)
    already_linked = {(l.doc_section_id, l.code_chunk_id) for l in links}

    for l in _embedding_links(code_chunks, doc_sections, embedder, similarity_threshold):
        if (l.doc_section_id, l.code_chunk_id) not in already_linked:
            links.append(l)
            already_linked.add((l.doc_section_id, l.code_chunk_id))

    return LinkGraph(code_chunks=code_chunks, doc_sections=doc_sections, links=links)
