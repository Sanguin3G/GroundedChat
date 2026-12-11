"""Quota-aware, checkpointed evaluation runs over the v1 dataset.

Fake runs use the tracked sample corpus and fixture providers; real runs use the
seeded knowledge bases, Gemini, and a sequential rate limiter. Both go through
the production `retrieve` -> `grounding_payload` -> `answer_request` path, so the
evaluation measures the prompt users actually get.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace

from django.conf import settings

from groundedchat.apps.chat.providers import (
    GenerationProvider,
    GenerationRequest,
    GenerationResult,
    MessageInput,
    StructuredGenerationProvider,
    StructuredGenerationRequest,
    get_generation_provider,
    get_verification_provider,
)
from groundedchat.apps.chat.services import generation
from groundedchat.apps.knowledge.models import KnowledgeBase
from groundedchat.apps.knowledge.services.embeddings import (
    EmbeddingProvider,
    GeminiEmbeddingProvider,
)
from groundedchat.apps.knowledge.services.fake_runtime import (
    FakeEmbeddingProvider,
    SampleCorpusStore,
)
from groundedchat.apps.knowledge.services.retrieval import retrieve

from .cases import (
    EvaluationCase,
    FixtureGenerationProvider,
    FixtureVerifierProvider,
    load_cases,
)
from .report import _category_metrics, _metrics_by_mode, _score_case, render_report

DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parents[3] / "data" / "evaluation"
MODES = ("balanced", "strict", "hybrid", "general")
SPLITS = ("calibration", "holdout", "all")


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
    fixture_store = SampleCorpusStore(link_documents=False, ignored_tokens=frozenset())
    fixture_embeddings = CachedEmbeddingProvider(FakeEmbeddingProvider(), accounting)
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


class _FixedQuery:
    """Hands `retrieve` an embedding the cache already paid for."""

    def __init__(self, embedding: list[float]) -> None:
        self.embedding = embedding

    def embed_query(self, _text: str) -> list[float]:
        return self.embedding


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
    observation: dict[str, object] = {"case_id": case.id, "mode": mode}
    request = GenerationRequest(
        messages=[MessageInput(role="user", content=case.question)],
        model=settings.GEMINI_DEFAULT_MODEL,
        thinking_level="low",
    )
    if mode == "general":
        result = generation_provider.generate(request)
        return observation | {
            "status": "success",
            "answer": result.content,
            "answer_status": "general",
            "grounding": None,
            "provider": result.provider,
        }
    query = embedding_provider.embed_query_for(case.knowledge_base, case.question)
    retrieval_result = retrieve(
        kb,
        case.question,
        mode,
        embedding_provider=_FixedQuery(query),
        vector_store=vector_store,
    )
    request = replace(
        request, grounding=generation.grounding_payload(kb, mode, retrieval_result)
    )
    content, metadata = generation.answer_request(
        request,
        inputs=["text"],
        knowledge_base=kb,
        mode=mode,
        retrieval_result=retrieval_result,
        generation_provider=generation_provider,
        verifier_provider=verifier_provider,
        verify=verify,
    )
    return observation | {
        "status": metadata.get("status", "success"),
        "answer": content,
        "answer_status": metadata.get("answer_status", "insufficient"),
        "grounding": metadata.get("grounding"),
        "provider": metadata.get("provider", "none"),
    }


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
