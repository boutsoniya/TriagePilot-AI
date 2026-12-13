"""Evidence-grounded response drafting with safe abstention.

This first version deliberately uses an extractive template, not an LLM. It
only drafts from retrieved knowledge-base passages and always returns citations.
"""
from .knowledge import search_knowledge
from .triage import check_policy, classify_ticket

MIN_EVIDENCE_SCORE = 0.2


def create_draft(subject: str, message: str, limit: int = 3) -> dict:
    triage = classify_ticket(subject, message)
    policy = check_policy(subject, message)

    base = {
        "triage": triage,
        "policy": policy,
        "citations": [],
        "draft": None,
        "generation_mode": "extractive_template",
    }

    if policy["requires_human_review"]:
        return {
            **base,
            "status": "human_review_required",
            "reason": "The request contains a sensitive action, security signal, or possible credential disclosure.",
        }

    results = search_knowledge(f"{subject} {message}", limit)
    evidence = [item for item in results if item["score"] >= MIN_EVIDENCE_SCORE]
    if not evidence:
        return {
            **base,
            "status": "abstained",
            "reason": "No sufficiently relevant approved knowledge-base passage was found.",
        }

    selected = evidence[:2]
    citations = [
        {
            "chunk_id": item["chunk_id"],
            "document_id": item["document_id"],
            "title": item["title"],
            "source": item["source"],
            "score": item["score"],
        }
        for item in selected
    ]
    evidence_text = "\n\n".join(
        f"From {item['title']}: {item['content']}" for item in selected
    )
    response = (
        "Thanks for contacting support. Based on our available support guidance, "
        "please review the following steps:\n\n"
        f"{evidence_text}\n\n"
        "If the guidance above does not resolve the issue, reply with the step "
        "where you got stuck so our support team can investigate further."
    )

    review_required = triage["requires_human_review"]
    return {
        **base,
        "status": "ready_for_review" if review_required else "drafted",
        "reason": (
            "The ticket is ambiguous or urgent, so a human must review this draft."
            if review_required
            else "A draft was assembled from retrieved knowledge-base evidence."
        ),
        "citations": citations,
        "draft": response,
    }
