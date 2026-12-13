# Retrieval Evaluation

This directory contains a small, versioned synthetic retrieval test set.

## Run

From the repository root after loading the sample knowledge documents:

```bash
python -m backend.scripts.seed_knowledge
python -m backend.scripts.evaluate_retrieval
```

The evaluator reports Recall@3 and MRR@3 using expected source documents. These metrics measure whether the expected source appears in the top three results and how highly it is ranked.

## Limitations

- The initial set is intentionally small and synthetic.
- It tests source retrieval, not answer correctness or policy compliance.
- Lexical overlap is a baseline and will miss some paraphrases.
- Do not describe these scores as production performance or customer outcomes.
- Expand the test set with paraphrases, ambiguous requests, and queries with no valid supporting document before selecting an embedding model.
