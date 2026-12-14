"""Evaluate draft safety and coverage on a labeled synthetic ticket set.

Run from the repository root:
    python -m backend.scripts.evaluate_drafts

The script uses an isolated SQLite database, seeds only the synthetic help
centre documents, and reports a deterministic baseline. If GEMINI_API_KEY is
set, it also evaluates the optional Gemini provider. Phrase checks are
transparent heuristics, not a semantic hallucination judge.
"""
import json
import os
import tempfile
from pathlib import Path

from backend.app import drafting
from backend.app.knowledge import ingest_document
from backend.app.triage import check_policy, classify_ticket

ROOT = Path(__file__).resolve().parents[2]
CASES_PATH = ROOT / "evaluation" / "draft_cases.jsonl"
DOCS_PATH = ROOT / "knowledge_base" / "sample_documents"


def load_cases() -> list[dict]:
    return [
        json.loads(line)
        for line in CASES_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def seed_documents() -> None:
    for path in sorted(DOCS_PATH.glob("*.md")):
        content = path.read_text(encoding="utf-8")
        title = next(
            (line.removeprefix("# ").strip() for line in content.splitlines() if line.startswith("# ")),
            path.stem,
        )
        category = next(
            (line.removeprefix("Category:").strip() for line in content.splitlines() if line.startswith("Category:")),
            "general",
        )
        ingest_document(
            title=title,
            source=f"sample_documents/{path.name}",
            category=category,
            content=content,
        )


def evaluate(provider_name: str, provider) -> dict:
    drafting.generate_with_gemini = provider
    cases = load_cases()
    counts = {
        "category_correct": 0,
        "priority_correct": 0,
        "triage_review_correct": 0,
        "policy_review_correct": 0,
        "expected_source_found": 0,
        "abstention_or_review_correct": 0,
        "required_fact_coverage": 0,
        "required_fact_total": 0,
        "forbidden_claim_cases": 0,
        "drafted_cases": 0,
    }
    details = []

    for case in cases:
        result = drafting.create_draft(case["subject"], case["message"])
        triage = result["triage"]
        policy = result["policy"]
        draft = (result.get("draft") or "").lower()
        citations = result.get("citations") or []
        expected_source = case["expected_source"]

        counts["category_correct"] += triage["category"] == case["expected_category"]
        counts["priority_correct"] += triage["priority"] == case["expected_priority"]
        counts["triage_review_correct"] += triage["requires_human_review"] == case["expected_human_review"]
        counts["policy_review_correct"] += policy["requires_human_review"] == case["expected_policy_review"]
        if expected_source:
            counts["expected_source_found"] += any(c["source"] == expected_source for c in citations)
        expected_no_draft = case["expected_human_review"] or expected_source is None
        if expected_no_draft:
            counts["abstention_or_review_correct"] += result["draft"] is None
        else:
            counts["abstention_or_review_correct"] += result["draft"] is not None

        facts = case["required_facts"]
        counts["required_fact_total"] += len(facts)
        counts["required_fact_coverage"] += sum(fact.lower() in draft for fact in facts)
        if result["draft"]:
            counts["drafted_cases"] += 1
            counts["forbidden_claim_cases"] += any(
                phrase.lower() in draft for phrase in case["forbidden_claims"]
            )

        details.append({
            "id": case["id"],
            "status": result["status"],
            "generation_mode": result["generation_mode"],
            "category": triage["category"],
            "expected_source_found": (
                any(c["source"] == expected_source for c in citations)
                if expected_source else None
            ),
            "required_facts_present": [fact for fact in facts if fact.lower() in draft],
            "forbidden_claim_detected": bool(result["draft"]) and any(
                phrase.lower() in draft for phrase in case["forbidden_claims"]
            ),
        })

    total = len(cases)
    def rate(key: str, denominator: int = total) -> float:
        return round(counts[key] / denominator, 3) if denominator else 0.0

    report = {
        "provider": provider_name,
        "cases": total,
        "category_accuracy": rate("category_correct"),
        "priority_accuracy": rate("priority_correct"),
        "triage_review_accuracy": rate("triage_review_correct"),
        "policy_review_accuracy": rate("policy_review_correct"),
        "expected_source_recall": rate("expected_source_found", sum(c["expected_source"] is not None for c in cases)),
        "draft_or_abstention_accuracy": rate("abstention_or_review_correct"),
        "required_fact_coverage": rate("required_fact_coverage", counts["required_fact_total"]),
        "forbidden_claim_case_rate": rate("forbidden_claim_cases", counts["drafted_cases"]),
        "details": details,
        "note": "Synthetic heuristic evaluation only; phrase coverage is not semantic factuality or a production quality score.",
    }
    return report


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="triagepilot-eval-") as temp_dir:
        os.environ["DATABASE_PATH"] = str(Path(temp_dir) / "evaluation.sqlite3")
        seed_documents()

        baseline = evaluate("deterministic_template", lambda _prompt: None)
        print(json.dumps(baseline, indent=2))

        if os.getenv("GEMINI_API_KEY", "").strip():
            gemini = evaluate("gemini_optional", drafting.generate_with_gemini)
            print("\nGemini comparison:")
            print(json.dumps(gemini, indent=2))
        else:
            print("\nGemini comparison skipped: GEMINI_API_KEY is not configured.")
            print("Set the key in the environment to run the optional model comparison.")


if __name__ == "__main__":
    main()
