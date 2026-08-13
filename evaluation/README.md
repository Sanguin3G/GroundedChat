# Grounding evaluation

`cases/groundedchat_v1.yaml` is the tracked, fictional-corpus benchmark. It
contains 36 cases split into calibration and holdout sets across MacroSoft
Vietnam, Sắm Đi Vietnam, and VinaQuick Motors. The cases cover retrieval,
authority/version conflicts, partial answers, false premises, live-data
requests, wrong-KB isolation, and Hybrid namesake contamination.

Run the quota-free fixture harness with:

```text
uv run python manage.py evaluate_grounding --provider=fake --split=all --mode=all
```

Real runs are explicit and sequential:

```text
uv run python manage.py evaluate_grounding --provider=real --split=calibration --mode=balanced --output=data/evaluation/baseline.json
```

Use `--resume` to continue an existing output without repeating completed
cases. Generated JSON and Markdown reports belong under `data/evaluation/` and
never contain provider credentials.
