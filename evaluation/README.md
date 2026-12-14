# Draft and Triage Evaluation

This directory contains versioned synthetic test cases for ticket triage,
policy review, evidence retrieval, and draft coverage.

## Run

From the repository root:

```bash
python -m backend.scripts.evaluate_drafts
```

The script creates a temporary SQLite database and seeds the synthetic help
centre documents. It always runs the deterministic drafting baseline. If
`GEMINI_API_KEY` is configured, it also runs the optional Gemini comparison.

## Metrics

- **Category accuracy / priority accuracy:** exact match against synthetic labels.
- **Triage review accuracy:** whether the rule-based triage asks for review when labeled.
- **Policy review accuracy:** whether policy checks flag the labeled cases.
- **Expected source recall:** whether the labeled source appears in draft citations.
- **Draft or abstention accuracy:** whether the system drafts for answerable safe cases and abstains for review-only/unanswerable cases.
- **Required fact coverage:** share of annotated evidence facts whose exact phrase appears in the draft.
- **Forbidden-claim case rate:** share of drafted cases containing one of the manually listed prohibited phrases.

## Limitations

- The dataset is small and entirely synthetic.
- Exact phrase coverage is a transparent heuristic, not semantic entailment.
- Forbidden phrase checks are not a comprehensive hallucination detector.
- Gemini scores can vary between runs and depend on the configured model.
- Do not present these results as customer outcomes or production performance.
- Review labels and expected sources are hand-authored and should be expanded and independently checked before model selection.
