"""Evidence-backed, SQLite graph expansion for the local RAG Lab."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Protocol

from django.conf import settings
from django.db import transaction

from groundedchat.apps.chat.providers import StructuredGenerationRequest

from ..models import (
    KnowledgeBase,
    KnowledgeDocument,
    KnowledgeGraphEdge,
    KnowledgeGraphNode,
)
from .retrieval import retrieve
from .vector_store import ChromaKnowledgeStore


@dataclass(frozen=True)
class ExtractedNode:
    key: str
    label: str
    node_type: str = "concept"
    properties: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ExtractedEdge:
    source_key: str
    target_key: str
    relation_type: str
    evidence_chunk_id: str
    evidence_excerpt: str


@dataclass(frozen=True)
class GraphExtraction:
    nodes: list[ExtractedNode]
    edges: list[ExtractedEdge]


class GraphExtractionProvider(Protocol):
    def extract(
        self, text: str, knowledge_base: str, evidence_chunk_id: str
    ) -> GraphExtraction:
        """Extract only explicitly supported relationships from one evidence chunk."""


class FakeGraphExtractionProvider:
    TERMS = {
        "buyer": "Buyer",
        "seller": "Seller",
        "official store": "Official Store",
        "electronics": "Electronics",
        "return": "Return",
        "refund": "Refund",
        "voucher": "Voucher",
        "cod": "COD",
        "shipping": "Shipping",
        "support": "Customer Support",
        "warranty": "Warranty",
        "battery": "Battery",
    }

    def extract(
        self, text: str, knowledge_base: str, evidence_chunk_id: str
    ) -> GraphExtraction:
        lowered = _normalize(text)
        found = [(term, label) for term, label in self.TERMS.items() if term in lowered]
        nodes = [ExtractedNode(_key(label), label, "concept") for _term, label in found]
        organization = ExtractedNode(
            _key(knowledge_base), knowledge_base, "organization"
        )
        nodes.append(organization)
        edges: list[ExtractedEdge] = []
        for _term, label in found[:5]:
            edges.append(
                ExtractedEdge(
                    organization.key,
                    _key(label),
                    "covers",
                    evidence_chunk_id,
                    text,
                )
            )
        for (_left_term, left), (_right_term, right) in zip(
            found, found[1:], strict=False
        ):
            edges.append(
                ExtractedEdge(
                    _key(left),
                    _key(right),
                    "related_to",
                    evidence_chunk_id,
                    text,
                )
            )
        return GraphExtraction(_unique_nodes(nodes), _unique_edges(edges))


# Gemini rejects OBJECT schemas without properties, so both item shapes are
# spelled out. Free-form node properties are not requested.
GRAPH_SCHEMA: dict[str, object] = {
    "type": "OBJECT",
    "properties": {
        "nodes": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "key": {"type": "STRING"},
                    "label": {"type": "STRING"},
                    "node_type": {"type": "STRING"},
                },
                "required": ["key", "label", "node_type"],
            },
        },
        "edges": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "source_key": {"type": "STRING"},
                    "target_key": {"type": "STRING"},
                    "relation_type": {"type": "STRING"},
                },
                "required": ["source_key", "target_key", "relation_type"],
            },
        },
    },
    "required": ["nodes", "edges"],
}


class GeminiGraphExtractionProvider:
    """Adapter through the existing structured Gemini seam."""

    def __init__(self, provider=None):
        if provider is None:
            from groundedchat.apps.chat.providers.gemini import GeminiGenerationProvider

            provider = GeminiGenerationProvider(api_key=settings.GEMINI_API_KEY)
        self.provider = provider

    def extract(
        self, text: str, knowledge_base: str, evidence_chunk_id: str
    ) -> GraphExtraction:
        request = self.provider.generate_structured(
            StructuredGenerationRequest(
                prompt=(
                    f"Knowledge base: {knowledge_base}\nEvidence ID: {evidence_chunk_id}\n"
                    "Extract only explicit entities and relationships in this evidence. "
                    "The corpus is private and fictional; do not use real-world knowledge. "
                    "Every relationship must cite the supplied evidence ID.\n\n"
                    f"Evidence:\n{text}"
                ),
                model=settings.GEMINI_DEFAULT_MODEL,
                system_instruction="Return compact JSON only; omit uncertain relationships.",
                schema=GRAPH_SCHEMA,
                max_output_tokens=2048,
            )
        )
        nodes = [
            ExtractedNode(
                str(item["key"]),
                str(item["label"]),
                str(item.get("node_type", "concept")),
                dict(item.get("properties", {})),
            )
            for item in request.get("nodes", [])
            if item.get("key") and item.get("label")
        ]
        edges = [
            ExtractedEdge(
                str(item["source_key"]),
                str(item["target_key"]),
                str(item["relation_type"]),
                evidence_chunk_id,
                text,
            )
            for item in request.get("edges", [])
            if item.get("source_key")
            and item.get("target_key")
            and item.get("relation_type")
        ]
        return GraphExtraction(_unique_nodes(nodes), _unique_edges(edges))


def build_graph(
    knowledge_base: KnowledgeBase,
    provider: GraphExtractionProvider | None = None,
    vector_store=None,
) -> dict[str, int]:
    provider = provider or FakeGraphExtractionProvider()
    store = vector_store or ChromaKnowledgeStore()
    staged: list[tuple[KnowledgeDocument, GraphExtraction]] = []
    for document in knowledge_base.documents.filter(
        status=KnowledgeDocument.STATUS_READY
    ):
        collection = store.collection_for(knowledge_base)
        result = collection.get(
            where={"document_id": str(document.pk)}, include=["documents", "metadatas"]
        )
        texts = result.get("documents") or []
        metadatas = result.get("metadatas") or []
        for text, metadata in zip(texts, metadatas, strict=False):
            chunk_id = str((metadata or {}).get("chunk_id", f"{document.pk}:0"))
            staged.append(
                (document, provider.extract(str(text), knowledge_base.name, chunk_id))
            )
    nodes_by_key: dict[str, ExtractedNode] = {}
    edges: list[tuple[KnowledgeDocument, ExtractedEdge]] = []
    for document, extraction in staged:
        nodes_by_key.update({node.key: node for node in extraction.nodes})
        edges.extend((document, edge) for edge in extraction.edges)
    with transaction.atomic():
        KnowledgeGraphEdge.objects.filter(knowledge_base=knowledge_base).delete()
        KnowledgeGraphNode.objects.filter(knowledge_base=knowledge_base).delete()
        stored = {
            key: KnowledgeGraphNode.objects.create(
                knowledge_base=knowledge_base,
                key=key,
                label=node.label,
                node_type=node.node_type,
                properties=node.properties,
            )
            for key, node in nodes_by_key.items()
        }
        edge_count = 0
        for document, edge in edges:
            source = stored.get(edge.source_key)
            target = stored.get(edge.target_key)
            if source is None or target is None or not edge.evidence_chunk_id:
                continue
            KnowledgeGraphEdge.objects.create(
                knowledge_base=knowledge_base,
                source_node=source,
                target_node=target,
                relation_type=edge.relation_type[:60],
                evidence_document=document,
                evidence_chunk_id=edge.evidence_chunk_id,
                evidence_excerpt=edge.evidence_excerpt,
            )
            edge_count += 1
    return {"nodes": len(nodes_by_key), "edges": edge_count, "documents": len(staged)}


def compare_retrieval(
    knowledge_base, query: str, *, embedding_provider=None, vector_store=None
) -> dict[str, object]:
    vector = retrieve(
        knowledge_base,
        query,
        "balanced",
        embedding_provider=embedding_provider,
        vector_store=vector_store,
    )
    doc_ids = {str(item.metadata.get("document_id")) for item in vector.retained}
    seed_edges = list(
        KnowledgeGraphEdge.objects.filter(
            knowledge_base=knowledge_base, evidence_document_id__in=doc_ids
        ).select_related("source_node", "target_node", "evidence_document")[:80]
    )
    seed_edge_ids = {edge.pk for edge in seed_edges}
    node_ids = {edge.source_node_id for edge in seed_edges} | {
        edge.target_node_id for edge in seed_edges
    }
    expanded_edges = list(
        KnowledgeGraphEdge.objects.filter(
            knowledge_base=knowledge_base, source_node_id__in=node_ids
        ).select_related("source_node", "target_node", "evidence_document")[:120]
    )
    all_edges = {edge.pk: edge for edge in (*seed_edges, *expanded_edges)}
    added = [
        edge.evidence_chunk_id
        for edge in all_edges.values()
        if str(edge.evidence_document_id) not in doc_ids
    ]
    nodes = {
        node.pk: node
        for edge in all_edges.values()
        for node in (edge.source_node, edge.target_node)
    }
    graph_evidence = _group_graph_evidence(all_edges.values(), doc_ids)
    return {
        "query": query,
        "vector": vector.as_metadata(knowledge_base),
        "nodes": [_node_payload(node, node.pk in node_ids) for node in nodes.values()],
        "edges": [
            _edge_payload(edge, edge.pk in seed_edge_ids) for edge in all_edges.values()
        ],
        "graph_evidence": graph_evidence,
        "added_evidence": list(dict.fromkeys(added)),
    }


def _node_payload(node, seed: bool) -> dict[str, object]:
    return {
        "id": node.pk,
        "key": node.key,
        "label": node.label,
        "type": node.node_type,
        "seed": seed,
        "properties": node.properties,
    }


def _edge_payload(edge, seed: bool) -> dict[str, object]:
    return {
        "id": edge.pk,
        "source": edge.source_node_id,
        "target": edge.target_node_id,
        "relation": edge.relation_type,
        "seed": seed,
        "path_kind": "vector seed" if seed else "graph expansion",
        "document": edge.evidence_document.title,
        "chunk_id": edge.evidence_chunk_id,
        "excerpt": edge.evidence_excerpt,
    }


def _group_graph_evidence(
    edges, seed_document_ids: set[str]
) -> list[dict[str, object]]:
    grouped: dict[tuple[int, str], dict[str, object]] = {}
    for edge in edges:
        key = (edge.evidence_document_id, edge.evidence_chunk_id)
        item = grouped.setdefault(
            key,
            {
                "document": edge.evidence_document.title,
                "document_id": edge.evidence_document_id,
                "chunk_id": edge.evidence_chunk_id,
                "excerpt": edge.evidence_excerpt,
                "relations": [],
                "edge_count": 0,
                "is_seed": str(edge.evidence_document_id) in seed_document_ids,
            },
        )
        relations = item["relations"]
        if edge.relation_type not in relations:
            relations.append(edge.relation_type)
        item["edge_count"] += 1
    return list(grouped.values())


def _key(value: str) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", _normalize(value)))


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    return "".join(
        char for char in decomposed if not unicodedata.combining(char)
    ).lower()


def _unique_nodes(nodes):
    return list({node.key: node for node in nodes}.values())


def _unique_edges(edges):
    return list(
        {
            (
                edge.source_key,
                edge.target_key,
                edge.relation_type,
                edge.evidence_chunk_id,
            ): edge
            for edge in edges
        }.values()
    )
