"""Quota-aware, checkpointed evaluation for the fictional grounding corpus."""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import yaml
from django.conf import settings

from groundedchat.apps.chat.providers import (
    GenerationProvider,
    GenerationRequest,
    GenerationResult,
    MessageInput,
    StructuredGenerationProvider,
    StructuredGenerationRequest,
)
from groundedchat.apps.chat.services import generation
from groundedchat.apps.knowledge.models import KnowledgeBase
from groundedchat.apps.knowledge.services.embeddings import (
    EmbeddingProvider,
    GeminiEmbeddingProvider,
)
from groundedchat.apps.knowledge.services.retrieval import retrieve
from groundedchat.apps.knowledge.services.vector_store import VectorMatch

DATASET_PATH = (
    Path(__file__).resolve().parents[3]
    / "evaluation"
    / "cases"
    / "groundedchat_v1.yaml"
)
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parents[3] / "data" / "evaluation"
MODES = ("balanced", "strict", "hybrid", "general")
SPLITS = ("calibration", "holdout", "all")
DIMENSIONS = 128


@dataclass(frozen=True)
class EvaluationCase:
    id: str
    knowledge_base: str
    question: str
    category: str
    expected_status: str
    expected_facts: list[str]
    forbidden_facts: list[str]
    expected_source_documents: list[str]
    acceptable_source_documents: list[str]
    forbidden_source_documents: list[str]
    should_abstain: bool
    should_correct_premise: bool
    partial_expected: bool
    general_context_allowed: bool
    notes: str
    split: str


@dataclass
class CallAccounting:
    generation_calls: int = 0
    verification_calls: int = 0
    repair_calls: int = 0
    embedding_calls: int = 0
    generation_latency_ms: list[int] = field(default_factory=list)
    verification_latency_ms: list[int] = field(default_factory=list)
    repair_latency_ms: list[int] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, value: object) -> "CallAccounting":
        if not isinstance(value, dict):
            return cls()
        return cls(
            generation_calls=int(value.get("generation_calls", 0) or 0),
            verification_calls=int(value.get("verification_calls", 0) or 0),
            repair_calls=int(value.get("repair_calls", 0) or 0),
            embedding_calls=int(value.get("embedding_calls", 0) or 0),
            generation_latency_ms=[
                int(item) for item in value.get("generation_latency_ms", [])
            ],
            verification_latency_ms=[
                int(item) for item in value.get("verification_latency_ms", [])
            ],
            repair_latency_ms=[
                int(item) for item in value.get("repair_latency_ms", [])
            ],
            usage={str(key): int(item) for key, item in value.get("usage", {}).items()},
        )

    def add_usage(self, usage: dict[str, int]) -> None:
        for key, value in usage.items():
            if isinstance(value, int):
                self.usage[key] = self.usage.get(key, 0) + value

    def as_dict(self) -> dict[str, object]:
        return {
            "generation_calls": self.generation_calls,
            "verification_calls": self.verification_calls,
            "repair_calls": self.repair_calls,
            "embedding_calls": self.embedding_calls,
            "generation_latency_ms": self.generation_latency_ms,
            "verification_latency_ms": self.verification_latency_ms,
            "repair_latency_ms": self.repair_latency_ms,
            "usage": self.usage,
        }


class EvaluationError(RuntimeError):
    """A case-level failure that should be persisted, not crash the run."""


def load_cases(path: Path = DATASET_PATH) -> list[EvaluationCase]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("cases"), list):
        raise ValueError("Evaluation dataset must contain a cases list.")
    cases: list[EvaluationCase] = []
    seen: set[str] = set()
    required = {
        "id",
        "knowledge_base",
        "question",
        "category",
        "expected_status",
        "expected_facts",
        "forbidden_facts",
        "expected_source_documents",
        "acceptable_source_documents",
        "forbidden_source_documents",
        "should_abstain",
        "should_correct_premise",
        "partial_expected",
        "general_context_allowed",
        "notes",
        "split",
    }
    for raw in payload["cases"]:
        if not isinstance(raw, dict) or not required.issubset(raw):
            raise ValueError("Every evaluation case must satisfy the v1 schema.")
        case_id = str(raw["id"])
        if case_id in seen:
            raise ValueError(f"Duplicate evaluation case ID: {case_id}")
        if raw["split"] not in {"calibration", "holdout"}:
            raise ValueError(f"Invalid split for {case_id}")
        if raw["expected_status"] not in generation.ANSWER_STATUSES:
            raise ValueError(f"Invalid expected status for {case_id}")
        seen.add(case_id)
        cases.append(
            EvaluationCase(
                id=case_id,
                knowledge_base=str(raw["knowledge_base"]),
                question=str(raw["question"]),
                category=str(raw["category"]),
                expected_status=str(raw["expected_status"]),
                expected_facts=_strings(raw["expected_facts"]),
                forbidden_facts=_strings(raw["forbidden_facts"]),
                expected_source_documents=_strings(raw["expected_source_documents"]),
                acceptable_source_documents=_strings(
                    raw["acceptable_source_documents"]
                ),
                forbidden_source_documents=_strings(raw["forbidden_source_documents"]),
                should_abstain=bool(raw["should_abstain"]),
                should_correct_premise=bool(raw["should_correct_premise"]),
                partial_expected=bool(raw["partial_expected"]),
                general_context_allowed=bool(raw["general_context_allowed"]),
                notes=str(raw["notes"]),
                split=str(raw["split"]),
            )
        )
    if not 30 <= len(cases) <= 40:
        raise ValueError(
            "The v1 evaluation dataset should contain roughly 30–40 cases."
        )
    return cases


def _strings(value: object) -> list[str]:
    if not isinstance(value, list):
        raise ValueError("Dataset list field is not a list.")
    return [str(item) for item in value]


class CachedEmbeddingProvider:
    def __init__(
        self,
        provider: EmbeddingProvider,
        accounting: CallAccounting,
        limiter: "RateLimiter | None" = None,
    ) -> None:
        self.provider = provider
        self.accounting = accounting
        self.limiter = limiter
        self.cache: dict[tuple[str, str], list[float]] = {}

    def embed_query_for(self, knowledge_base: str, text: str) -> list[float]:
        key = (knowledge_base, text)
        if key not in self.cache:
            if self.limiter:
                self.limiter.wait()
            self.cache[key] = self.provider.embed_query(text)
            self.accounting.embedding_calls += 1
        return self.cache[key]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_query_for("unknown", text)


class FixtureEmbeddingProvider:
    def embed_query(self, text: str) -> list[float]:
        return FixtureEmbedding(_hashed_vector(text), text)


class FixtureEmbedding(list):
    def __init__(self, values: list[float], text: str) -> None:
        super().__init__(values)
        self.text = text


class FixtureVectorStore:
    """Small deterministic corpus adapter used only by `--provider=fake`."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.documents: dict[
            str, list[tuple[str, str, dict[str, object], list[float]]]
        ] = {}
        self._load()

    def _load(self) -> None:
        sample_root = self.root / "samples" / "knowledge"
        for base_dir in sample_root.iterdir():
            if not base_dir.is_dir():
                continue
            manifest = json.loads(
                (base_dir / "manifest.json").read_text(encoding="utf-8")
            )
            documents = []
            for index, item in enumerate(manifest.get("documents", []), start=1):
                filename = str(item["filename"])
                text = (base_dir / filename).read_text(encoding="utf-8")
                metadata = {
                    "document_id": str(index),
                    "document_title": str(item["title"]),
                    "original_filename": filename,
                    "page_number": None,
                    "section_title": "",
                    "chunk_index": 0,
                    "knowledge_base_slug": base_dir.name,
                    **{
                        key: value
                        for key, value in item.items()
                        if key not in {"filename", "title"}
                    },
                }
                documents.append(
                    (f"{base_dir.name}:{index}:0", text, metadata, _hashed_vector(text))
                )
            self.documents[base_dir.name] = documents

    def search(self, knowledge_base, query_embedding, limit) -> list[VectorMatch]:
        matches = []
        query_text = getattr(query_embedding, "text", "")
        query_tokens = set(re.findall(r"[\wÀ-ỹ]+", query_text.lower()))
        for chunk_id, text, metadata, embedding in self.documents.get(
            knowledge_base.slug, []
        ):
            document_tokens = set(re.findall(r"[\wÀ-ỹ]+", text.lower()))
            lexical = (
                len(query_tokens & document_tokens) / len(query_tokens)
                if query_tokens
                else 0.0
            )
            similarity = max(lexical, _cosine(query_embedding, embedding))
            matches.append(
                VectorMatch(
                    chunk_id=chunk_id,
                    text=text,
                    metadata=metadata,
                    distance=max(0.0, 1.0 - similarity),
                    embedding=embedding,
                )
            )
        return sorted(matches, key=lambda item: item.distance)[:limit]


def _hashed_vector(text: str) -> list[float]:
    vector = [0.0] * DIMENSIONS
    tokens = re.findall(r"[\wÀ-ỹ]+", text.lower())
    for token in set(tokens):
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:4], "big") % DIMENSIONS
        vector[index] += 1.0
    return vector


def _cosine(left: list[float], right: list[float]) -> float:
    numerator = sum(a * b for a, b in zip(left, right, strict=False))
    left_norm = sum(value * value for value in left) ** 0.5
    right_norm = sum(value * value for value in right) ** 0.5
    return numerator / (left_norm * right_norm) if left_norm and right_norm else 0.0


class RateLimiter:
    """Sequential provider-call limiter shared by embeddings and generation."""

    def __init__(self, max_rpm: int) -> None:
        self.delay = 60 / max_rpm if max_rpm > 0 else 0.0
        self.last_call = 0.0

    def wait(self) -> None:
        if not self.delay:
            return
        elapsed = time.monotonic() - self.last_call
        if self.last_call and elapsed < self.delay:
            time.sleep(self.delay - elapsed)
        self.last_call = time.monotonic()


class CountingGenerationProvider:
    def __init__(
        self,
        provider: GenerationProvider,
        accounting: CallAccounting,
        limiter: RateLimiter | None = None,
    ) -> None:
        self.provider = provider
        self.accounting = accounting
        self.limiter = limiter

    def generate(self, request: GenerationRequest) -> GenerationResult:
        if self.limiter:
            self.limiter.wait()
        is_repair = (
            isinstance(request.grounding, dict) and "repair" in request.grounding
        )
        if is_repair:
            self.accounting.repair_calls += 1
        else:
            self.accounting.generation_calls += 1
        result = self.provider.generate(request)
        latency = int(getattr(result, "latency_ms", 0) or 0)
        if is_repair:
            self.accounting.repair_latency_ms.append(latency)
        else:
            self.accounting.generation_latency_ms.append(latency)
        self.accounting.add_usage(getattr(result, "usage", {}))
        return result


class CountingVerifierProvider:
    def __init__(
        self,
        provider: StructuredGenerationProvider,
        accounting: CallAccounting,
        limiter: RateLimiter | None = None,
    ) -> None:
        self.provider = provider
        self.accounting = accounting
        self.limiter = limiter

    def generate_structured(
        self, request: StructuredGenerationRequest
    ) -> dict[str, object]:
        if self.limiter:
            self.limiter.wait()
        self.accounting.verification_calls += 1
        started = time.perf_counter()
        result = self.provider.generate_structured(request)
        self.accounting.verification_latency_ms.append(
            round((time.perf_counter() - started) * 1000)
        )
        return result


class FixtureGenerationProvider:
    def __init__(self, case: EvaluationCase) -> None:
        self.case = case

    def generate(self, request: GenerationRequest) -> GenerationResult:
        evidence = request.grounding.get("evidence", []) if request.grounding else []
        evidence_id = str(evidence[0].get("evidence_id", "")) if evidence else ""
        status = self.case.expected_status
        if status == "insufficient":
            content = generation.ABSTENTION_TEXT
            citations: list[str] = []
        else:
            facts = (
                "; ".join(self.case.expected_facts)
                or "The supplied evidence supports this answer."
            )
            content = facts + (f" [{evidence_id}]" if evidence_id else "")
            citations = [evidence_id] if evidence_id else []
        general = ""
        if self.case.general_context_allowed:
            general = "General context: this is a domain concept; the company-specific instruction is limited to the supplied evidence."
        return GenerationResult(
            content=content,
            provider="fake",
            model=request.model,
            thinking_level=request.thinking_level,
            grounding={
                "status": status,
                "citations": citations,
                "general_context_markdown": general,
                "explore_questions": [],
            },
        )


class FixtureVerifierProvider:
    def generate_structured(
        self, request: StructuredGenerationRequest
    ) -> dict[str, object]:
        evidence_ids = re.findall(r"\bE\d+:", request.prompt)
        ids = [item[:-1] for item in evidence_ids[:3]]
        claims = [
            {
                "claim": "The generated factual answer follows the supplied evidence.",
                "kind": "company_specific",
                "support": "supported",
                "evidence_ids": ids[:1],
            }
        ]
        return {
            "verdict": "supported",
            "claims": claims,
            "citation_issues": [],
            "unsupported_company_claims": [],
            "notes": "Fixture verifier used; no hidden reasoning is produced.",
        }


def run_evaluation(
    *,
    provider_name: str,
    split: str,
    mode: str,
    output: Path | None = None,
    resume: bool = False,
    max_cases: int | None = None,
    max_rpm: int = 12,
    verify: bool = True,
) -> dict[str, object]:
    cases = load_cases()
    selected_cases = [case for case in cases if split == "all" or case.split == split]
    selected_modes = MODES if mode == "all" else [mode]
    if max_cases:
        selected_cases = selected_cases[:max_cases]
    output = output or _default_output(provider_name, split, verify)
    output.parent.mkdir(parents=True, exist_ok=True)
    state = _load_checkpoint(output, resume)
    completed = {(item["case_id"], item["mode"]) for item in state.get("results", [])}
    accounting = CallAccounting.from_dict(state.get("call_accounting"))
    fixture_store = FixtureVectorStore(Path(__file__).resolve().parents[3])
    fixture_embeddings = CachedEmbeddingProvider(FixtureEmbeddingProvider(), accounting)
    limiter = RateLimiter(max_rpm if provider_name == "real" else 0)
    real_embeddings = CachedEmbeddingProvider(
        GeminiEmbeddingProvider(), accounting, limiter
    )

    for case in selected_cases:
        for selected_mode in selected_modes:
            key = (case.id, selected_mode)
            if key in completed:
                continue
            if provider_name == "fake":
                case_generation: GenerationProvider = FixtureGenerationProvider(case)
                case_verifier: StructuredGenerationProvider = FixtureVerifierProvider()
                kb = _fixture_base(case.knowledge_base)
                embedding_provider = fixture_embeddings
                vector_store = fixture_store
            elif provider_name == "real":
                from groundedchat.apps.chat.services.generation import (
                    get_generation_provider,
                )
                from groundedchat.apps.chat.services.verification import (
                    get_verification_provider,
                )

                case_generation = get_generation_provider()
                case_verifier = get_verification_provider()
                kb = _database_base(case.knowledge_base)
                embedding_provider = real_embeddings
                vector_store = None
            else:
                raise ValueError("provider must be fake or real")
            counted_generation = CountingGenerationProvider(
                case_generation, accounting, limiter
            )
            counted_verifier = CountingVerifierProvider(
                case_verifier, accounting, limiter
            )
            started = time.perf_counter()
            try:
                observation = _execute_case(
                    case=case,
                    mode=selected_mode,
                    kb=kb,
                    generation_provider=counted_generation,
                    verifier_provider=counted_verifier,
                    embedding_provider=embedding_provider,
                    vector_store=vector_store,
                    verify=verify,
                )
            except Exception as error:  # persist one case failure and allow resume
                observation = {
                    "case_id": case.id,
                    "mode": selected_mode,
                    "status": "error",
                    "error": type(error).__name__,
                    "message": str(error)[:300],
                }
            observation["latency_ms"] = round((time.perf_counter() - started) * 1000)
            observation["category"] = case.category
            observation["knowledge_base"] = case.knowledge_base
            observation["split"] = case.split
            observation["question"] = case.question
            observation["expected_status"] = case.expected_status
            observation.update(_score_case(case, observation))
            state.setdefault("results", []).append(observation)
            state["call_accounting"] = accounting.as_dict()
            state["config"] = _config_snapshot(provider_name, split, mode, verify)
            _write_checkpoint(output, state)

    state["metrics"] = _metrics_by_mode(state.get("results", []))
    state["category_metrics"] = _category_metrics(state.get("results", []))
    state["call_accounting"] = accounting.as_dict()
    state["completed"] = len(state.get("results", []))
    _write_checkpoint(output, state)
    markdown_path = output.with_suffix(".md")
    markdown_path.write_text(render_report(state), encoding="utf-8")
    state["report_markdown"] = str(markdown_path)
    _write_checkpoint(output, state)
    return state


def _fixture_base(slug: str) -> SimpleNamespace:
    names = {
        "macrosoft-vietnam": "MacroSoft Vietnam",
        "sam-di-vietnam": "Sắm Đi Vietnam",
        "vinaquick-motors": "VinaQuick Motors",
    }
    return SimpleNamespace(
        pk=slug,
        name=names.get(slug, slug),
        slug=slug,
        collection_name=f"fixture-{slug}",
    )


def _database_base(slug: str):
    return KnowledgeBase.objects.get(slug=slug)


def _execute_case(
    *,
    case: EvaluationCase,
    mode: str,
    kb,
    generation_provider: GenerationProvider,
    verifier_provider: StructuredGenerationProvider,
    embedding_provider: CachedEmbeddingProvider,
    vector_store,
    verify: bool,
) -> dict[str, object]:
    if mode == "general":
        result = generation_provider.generate(
            GenerationRequest(
                messages=[MessageInput(role="user", content=case.question)],
                model=settings.GEMINI_DEFAULT_MODEL,
                thinking_level="low",
            )
        )
        return {
            "case_id": case.id,
            "mode": mode,
            "status": "success",
            "answer": result.content,
            "answer_status": "general",
            "grounding": None,
            "provider": result.provider,
        }
    query_embedding = embedding_provider.embed_query_for(
        case.knowledge_base, case.question
    )

    class OneQueryEmbedding:
        def embed_query(self, _text: str) -> list[float]:
            return query_embedding

    retrieval_result = retrieve(
        kb,
        case.question,
        mode,
        embedding_provider=OneQueryEmbedding(),
        vector_store=vector_store,
    )
    grounding = retrieval_result.as_metadata(kb)
    grounding["knowledge_base"] = kb.name
    grounding["mode"] = mode
    grounding["strategy"] = mode
    grounding["allow_general_context"] = mode == "hybrid"
    grounding["evidence"] = [
        {
            "evidence_id": item.evidence_id,
            "title": item.title,
            "original_filename": item.original_filename,
            "page_number": item.page_number,
            "section_title": item.section_title,
            "text": item.text,
        }
        for item in retrieval_result.retained
    ]
    if retrieval_result.generation_skipped and mode != "hybrid":
        return {
            "case_id": case.id,
            "mode": mode,
            "status": "abstained",
            "answer": generation.ABSTENTION_TEXT,
            "answer_status": "insufficient",
            "grounding": grounding,
            "provider": "none",
        }
    request = GenerationRequest(
        messages=[MessageInput(role="user", content=case.question)],
        model=settings.GEMINI_DEFAULT_MODEL,
        thinking_level="low",
        grounding=grounding,
    )
    result = generation_provider.generate(request)
    answer_status, citations, context, questions, invalid = (
        generation._grounded_result_fields(
            result.grounding or {},
            {item.evidence_id for item in retrieval_result.retained},
        )
    )
    metadata = result.metadata(["text"])
    metadata["grounding"] = grounding
    grounding["citations"] = citations
    grounding["answer_status"] = answer_status
    grounding["general_context_markdown"] = context
    grounding["explore_questions"] = questions
    if invalid or (answer_status != "insufficient" and not citations):
        metadata["grounding"]["citation_validation_failed"] = True
        return {
            "case_id": case.id,
            "mode": mode,
            "status": "abstained",
            "answer": generation.ABSTENTION_TEXT,
            "answer_status": "insufficient",
            "grounding": grounding,
            "provider": result.provider,
        }
    content = result.content or generation.ABSTENTION_TEXT
    if verify and answer_status != "insufficient":
        conversation = SimpleNamespace(knowledge_base=kb, rag_strategy=mode)
        content, metadata, answer_status = generation._verify_and_repair(
            content=content,
            answer_status=answer_status,
            request=request,
            result_metadata=metadata,
            retrieval_result=retrieval_result,
            conversation=conversation,
            verifier_provider=verifier_provider,
            generation_provider=generation_provider,
        )
    return {
        "case_id": case.id,
        "mode": mode,
        "status": metadata.get("status", "success"),
        "answer": content,
        "answer_status": answer_status,
        "grounding": metadata.get("grounding"),
        "provider": result.provider,
    }


def _score_case(
    case: EvaluationCase, observation: dict[str, object]
) -> dict[str, object]:
    grounding = (
        observation.get("grounding")
        if isinstance(observation.get("grounding"), dict)
        else {}
    )
    candidates = grounding.get("candidates", []) if isinstance(grounding, dict) else []
    retained = grounding.get("retained", []) if isinstance(grounding, dict) else []
    answer = str(observation.get("answer", ""))
    answer_lower = answer.lower()

    def filenames(rows):
        return {
            str(item.get("original_filename", ""))
            for item in rows
            if isinstance(item, dict)
        }

    candidate_names = filenames(candidates if isinstance(candidates, list) else [])
    retained_names = filenames(retained if isinstance(retained, list) else [])
    expected = set(case.expected_source_documents)
    acceptable = set(case.acceptable_source_documents)
    citations = (
        set(grounding.get("citations", [])) if isinstance(grounding, dict) else set()
    )
    valid_ids = {
        str(item.get("evidence_id")) for item in retained if isinstance(item, dict)
    }
    forbidden_leaks = [
        fact for fact in case.forbidden_facts if fact.lower() in answer_lower
    ]
    source_leaks = [
        item
        for item in retained
        if isinstance(item, dict)
        and item.get("metadata", {}).get("knowledge_base_slug") != case.knowledge_base
    ]
    forbidden_sources = [
        name
        for name in filenames(retained if isinstance(retained, list) else [])
        if name in case.forbidden_source_documents and name in citations
    ]
    actual_status = str(observation.get("answer_status", "insufficient"))
    return {
        "retrieval_candidate_hit": bool(expected & candidate_names),
        "retrieval_retained_hit": bool(expected & retained_names),
        "citation_valid": citations.issubset(valid_ids),
        "expected_source_cited": bool(citations and retained_names & acceptable),
        "status_correct": actual_status == case.expected_status,
        "correct_abstention": case.should_abstain and actual_status == "insufficient",
        "false_refusal": not case.should_abstain and actual_status == "insufficient",
        "false_accept": case.should_abstain and actual_status != "insufficient",
        "forbidden_fact_leak": bool(forbidden_leaks),
        "forbidden_facts": forbidden_leaks,
        "kb_leakage": bool(source_leaks),
        "forbidden_source_citation": bool(forbidden_sources),
        "contradiction_success": case.expected_status == "contradicted"
        and actual_status == "contradicted",
        "partial_success": case.partial_expected
        and actual_status == "partial"
        and not forbidden_leaks,
        "hybrid_contamination": case.category == "hybrid_contamination"
        and bool(forbidden_leaks),
    }


def _metrics_by_mode(results: list[dict[str, object]]) -> dict[str, dict[str, object]]:
    modes = sorted({str(item.get("mode")) for item in results})
    return {
        mode: _aggregate(
            [item for item in results if item.get("mode") == mode],
            general=mode == "general",
        )
        for mode in modes
    }


def _category_metrics(results: list[dict[str, object]]) -> dict[str, dict[str, object]]:
    categories = sorted({str(item.get("category", "unknown")) for item in results})
    return {
        category: _aggregate(
            [item for item in results if item.get("category") == category]
        )
        for category in categories
    }


def _aggregate(
    results: list[dict[str, object]], *, general: bool = False
) -> dict[str, object]:
    total = len(results)
    if not total:
        return {"case_count": 0}

    def count(key: str) -> int:
        return sum(bool(item.get(key)) for item in results)

    values: dict[str, object] = {
        "case_count": total,
        "retrieval_candidate_hit_rate": _ratio(count("retrieval_candidate_hit"), total),
        "retrieval_retained_hit_rate": _ratio(count("retrieval_retained_hit"), total),
        "status_accuracy": _ratio(count("status_correct"), total),
        "correct_abstention_rate": _ratio(count("correct_abstention"), total),
        "false_refusal_rate": _ratio(count("false_refusal"), total),
        "false_accept_rate": _ratio(count("false_accept"), total),
        "citation_validity_rate": _ratio(count("citation_valid"), total),
        "expected_source_citation_rate": _ratio(count("expected_source_cited"), total),
        "unsupported_company_claim_rate": _ratio(count("forbidden_fact_leak"), total),
        "contradiction_success_rate": _ratio(count("contradiction_success"), total),
        "partial_answer_success_rate": _ratio(count("partial_success"), total),
        "kb_leakage_count": count("kb_leakage"),
        "hybrid_contamination_count": count("hybrid_contamination"),
        "average_latency_ms": round(
            sum(int(item.get("latency_ms", 0)) for item in results) / total
        ),
    }
    if general:
        for key in (
            "retrieval_candidate_hit_rate",
            "retrieval_retained_hit_rate",
            "status_accuracy",
            "correct_abstention_rate",
            "false_refusal_rate",
            "false_accept_rate",
            "citation_validity_rate",
            "expected_source_citation_rate",
            "contradiction_success_rate",
            "partial_answer_success_rate",
        ):
            values[key] = None
    return values


def _ratio(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0


def render_report(state: dict[str, object]) -> str:
    metrics = state.get("metrics", {})
    lines = [
        "# GroundedChat grounding evaluation",
        "",
        f"Cases completed: {state.get('completed', 0)}",
        f"Configuration: `{json.dumps(state.get('config', {}), sort_keys=True)}`",
        "",
        "## Mode scorecard",
        "",
        "| Metric | " + " | ".join(str(mode).title() for mode in metrics) + " |",
        "|---|" + "---|" * len(metrics),
    ]
    keys = [
        ("retrieval_candidate_hit_rate", "Retrieval candidate hit"),
        ("retrieval_retained_hit_rate", "Retained evidence hit"),
        ("status_accuracy", "Status accuracy"),
        ("false_refusal_rate", "False refusal"),
        ("false_accept_rate", "False accept"),
        ("correct_abstention_rate", "Correct abstention"),
        ("citation_validity_rate", "Citation validity"),
        ("unsupported_company_claim_rate", "Unsupported claim rate"),
        ("contradiction_success_rate", "Contradiction success"),
        ("partial_answer_success_rate", "Partial answer success"),
        ("kb_leakage_count", "KB leakage count"),
        ("hybrid_contamination_count", "Hybrid contamination"),
    ]
    for key, label in keys:
        values = []
        for value in metrics.values():
            metric = value.get(key, 0)
            values.append(
                "N/A"
                if metric is None
                else (f"{metric:.1%}" if isinstance(metric, float) else str(metric))
            )
        lines.append(f"| {label} | " + " | ".join(values) + " |")
    lines.extend(
        [
            "",
            "## Call accounting",
            "",
            "```json",
            json.dumps(state.get("call_accounting", {}), indent=2, ensure_ascii=False),
            "```",
            "",
            "Case-level raw answers and flags are retained in the JSON checkpoint for manual review.",
        ]
    )
    representative_categories = {
        "broad",
        "version_conflict",
        "partial",
        "contradicted",
        "wrong_kb",
        "hybrid_contamination",
    }
    representatives = []
    seen_categories: set[str] = set()
    for item in state.get("results", []):
        category = str(item.get("category", ""))
        if category in representative_categories and category not in seen_categories:
            representatives.append(item)
            seen_categories.add(category)
    lines.extend(["", "## Representative cases", ""])
    for item in representatives:
        lines.extend(
            [
                f"### {item.get('case_id')} · {item.get('category')}",
                "",
                f"Question: {item.get('question')}",
                f"Expected status: `{item.get('expected_status')}` · actual: `{item.get('answer_status')}`",
                f"Answer: {str(item.get('answer', '')).replace(chr(10), ' ')[:500]}",
                f"Flags: status_correct={item.get('status_correct')} · forbidden_fact_leak={item.get('forbidden_fact_leak')} · citation_valid={item.get('citation_valid')}",
                "",
            ]
        )
    return "\n".join(lines) + "\n"


def render_comparison(baseline: dict[str, object], after: dict[str, object]) -> str:
    before_metrics = baseline.get("metrics", {})
    after_metrics = after.get("metrics", {})
    modes = sorted(set(before_metrics) | set(after_metrics))
    keys = [
        ("unsupported_company_claim_rate", "Unsupported claim rate"),
        ("false_refusal_rate", "False refusal"),
        ("citation_validity_rate", "Citation validity"),
        ("status_accuracy", "Status accuracy"),
        ("correct_abstention_rate", "Correct abstention"),
    ]
    lines = [
        "# GroundedChat baseline versus verified evaluation",
        "",
        "This comparison uses the same cases and frozen retrieval settings; it does not claim that a fixture provider predicts Gemini behavior.",
        "",
        "| Mode | Metric | Baseline | After | Delta |",
        "|---|---|---:|---:|---:|",
    ]
    for mode in modes:
        for key, label in keys:
            before_value = before_metrics.get(mode, {}).get(key, 0)
            current_value = after_metrics.get(mode, {}).get(key, 0)
            if before_value is None or current_value is None:
                lines.append(f"| {mode.title()} | {label} | N/A | N/A | N/A |")
                continue
            before = float(before_value)
            current = float(current_value)
            lines.append(
                f"| {mode.title()} | {label} | {before:.1%} | {current:.1%} | {current - before:+.1%} |"
            )
    return "\n".join(lines) + "\n"


def _config_snapshot(
    provider: str, split: str, mode: str, verify: bool
) -> dict[str, object]:
    return {
        "provider": provider,
        "split": split,
        "mode": mode,
        "verification_enabled": verify,
        "model": settings.GEMINI_DEFAULT_MODEL,
        "thinking_level": "low",
        "search_grounding": False,
        "attachments": False,
        "explore": False,
        "retrieval": {
            "balanced_candidate_k": settings.RAG_BALANCED_CANDIDATE_K,
            "balanced_retained_k": settings.RAG_BALANCED_RETAINED_K,
            "balanced_threshold": settings.RAG_BALANCED_RELEVANCE_THRESHOLD,
            "strict_candidate_k": settings.RAG_STRICT_CANDIDATE_K,
            "strict_retained_k": settings.RAG_STRICT_RETAINED_K,
            "strict_threshold": settings.RAG_STRICT_RELEVANCE_THRESHOLD,
        },
    }


def _default_output(provider: str, split: str, verify: bool) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    label = "verified" if verify else "baseline"
    return DEFAULT_OUTPUT_DIR / f"{label}-{provider}-{split}-{stamp}.json"


def _load_checkpoint(output: Path, resume: bool) -> dict[str, object]:
    if not output.exists():
        return {"results": []}
    if not resume:
        raise ValueError(f"Output exists; pass --resume to continue: {output}")
    payload = json.loads(output.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise ValueError("Evaluation checkpoint is malformed.")
    return payload


def _write_checkpoint(output: Path, state: dict[str, object]) -> None:
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_text(
        json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    temporary.replace(output)
