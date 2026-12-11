"""Per-case scoring, aggregate metrics, and Markdown reports."""

from __future__ import annotations

import json

from .cases import EvaluationCase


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
