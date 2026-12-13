"""Evaluate top-k lexical retrieval against a small, versioned synthetic query set.

Run after seeding the local database:
    python -m backend.scripts.evaluate_retrieval
"""
import json
from pathlib import Path

from backend.app.knowledge import search_knowledge

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "evaluation" / "retrieval_cases.jsonl"


def main() -> None:
    cases = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]
    hits_at_3 = 0
    reciprocal_ranks = []
    for case in cases:
        results = search_knowledge(case["query"], limit=3)
        sources = [item["source"] for item in results]
        try:
            rank = sources.index(case["expected_source"]) + 1
        except ValueError:
            rank = 0
        if rank:
            hits_at_3 += 1
            reciprocal_ranks.append(1 / rank)
        else:
            reciprocal_ranks.append(0)
        print(f'{case["id"]}: expected={case["expected_source"]} rank={rank or "MISS"}')
    total = len(cases)
    recall_at_3 = hits_at_3 / total if total else 0
    mrr = sum(reciprocal_ranks) / total if total else 0
    print(f"\nCases: {total}")
    print(f"Recall@3: {recall_at_3:.3f}")
    print(f"MRR@3:    {mrr:.3f}")
    print("Note: these are synthetic baseline results, not customer outcomes.")


if __name__ == "__main__":
    main()
