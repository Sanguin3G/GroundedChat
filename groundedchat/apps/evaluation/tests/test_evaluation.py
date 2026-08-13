from __future__ import annotations

import json

from groundedchat.apps.evaluation.services import (
    load_cases,
    run_evaluation,
)


def test_dataset_has_calibration_and_holdout_cases():
    cases = load_cases()

    assert 30 <= len(cases) <= 40
    assert {case.split for case in cases} == {"calibration", "holdout"}
    assert {case.knowledge_base for case in cases} == {
        "macrosoft-vietnam",
        "sam-di-vietnam",
        "vinaquick-motors",
    }
    assert {case.category for case in cases} >= {
        "broad",
        "precise",
        "cross_document",
        "scope",
        "version_conflict",
        "partial",
        "contradicted",
        "unanswerable",
        "live_data",
        "wrong_kb",
        "hybrid_contamination",
    }


def test_fake_evaluator_checkpoints_and_resumes_without_repeating(tmp_path):
    output = tmp_path / "evaluation.json"
    first = run_evaluation(
        provider_name="fake",
        split="calibration",
        mode="balanced",
        output=output,
        max_cases=1,
        max_rpm=0,
    )
    assert first["completed"] == 1

    second = run_evaluation(
        provider_name="fake",
        split="calibration",
        mode="balanced",
        output=output,
        resume=True,
        max_cases=2,
        max_rpm=0,
    )

    assert second["completed"] == 2
    assert len({(item["case_id"], item["mode"]) for item in second["results"]}) == 2
    saved = json.loads(output.read_text(encoding="utf-8"))
    assert saved["call_accounting"]["embedding_calls"] == 2


def test_fake_evaluator_records_metrics_and_call_accounting(tmp_path):
    report = run_evaluation(
        provider_name="fake",
        split="holdout",
        mode="hybrid",
        output=tmp_path / "holdout.json",
        max_cases=3,
        max_rpm=0,
    )

    assert report["metrics"]["hybrid"]["case_count"] == 3
    assert report["call_accounting"]["embedding_calls"] == 3
    assert report["call_accounting"]["generation_calls"] >= 0
