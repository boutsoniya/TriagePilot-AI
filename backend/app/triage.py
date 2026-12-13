"""Deterministic ticket triage and safety gate.

Explainable baseline rules, not an ML classifier. Use labeled evaluations before
replacing or augmenting these rules with an LLM.
"""
import re

CATEGORY_RULES = {
    "account_access": {"login", "sign in", "password", "reset", "locked", "mfa", "2fa", "otp"},
    "billing": {"bill", "billing", "charge", "charged", "refund", "invoice", "payment", "subscription"},
    "technical_support": {"error", "bug", "crash", "loading", "slow", "outage", "broken", "website"},
}
URGENT_TERMS = {"urgent", "asap", "outage", "down", "cannot access", "can't access", "data loss"}
SECURITY_TERMS = {"hacked", "account takeover", "fraud", "phishing", "stolen", "suspicious login"}
SENSITIVE_ACTION_TERMS = {"refund", "charge reversal", "change payment", "delete account", "close account", "unlock account"}
CREDENTIAL_TERMS = {"password", "one-time code", "one time code", "otp", "recovery code", "api key", "access token", "cvv"}


def _contains(text: str, phrases: set[str]) -> list[str]:
    normalized = re.sub(r"[^a-z0-9]+", " ", text.lower())
    normalized = re.sub(r"\\s+", " ", normalized).strip()
    matches = []
    for phrase in phrases:
        normalized_phrase = re.sub(r"[^a-z0-9]+", " ", phrase.lower()).strip()
        pattern = rf"(?<![a-z0-9]){re.escape(normalized_phrase)}(?![a-z0-9])"
        if re.search(pattern, normalized):
            matches.append(phrase)
    return sorted(matches)


def classify_ticket(subject: str, message: str) -> dict:
    text = f"{subject} {message}".lower()
    scores = {category: sum(term in text for term in terms) for category, terms in CATEGORY_RULES.items()}
    best = max(scores, key=scores.get)
    if scores[best] == 0:
        category, confidence = "general", 0.0
    else:
        ordered = sorted(scores.values(), reverse=True)
        category = best
        confidence = round(ordered[0] / max(sum(scores.values()), 1), 2)
        if len(ordered) > 1 and ordered[0] == ordered[1]:
            category, confidence = "general", 0.0

    urgent = _contains(text, URGENT_TERMS)
    security = _contains(text, SECURITY_TERMS)
    reasons = []
    if urgent:
        reasons.append("urgency_language_detected")
    if security:
        reasons.append("security_risk_language_detected")
    if confidence == 0:
        reasons.append("classification_ambiguous_or_unknown")
    return {
        "category": category,
        "priority": "high" if urgent or security else "normal",
        "confidence": confidence,
        "category_scores": scores,
        "reason_codes": reasons,
        "requires_human_review": bool(urgent or security or confidence == 0),
    }


def check_policy(subject: str, message: str, proposed_action: str | None = None) -> dict:
    text = f"{subject} {message} {proposed_action or ''}".lower()
    sensitive = _contains(text, SENSITIVE_ACTION_TERMS)
    credentials = _contains(text, CREDENTIAL_TERMS)
    security = _contains(text, SECURITY_TERMS)
    reasons = []
    if sensitive:
        reasons.append("sensitive_account_or_payment_action")
    if credentials:
        reasons.append("credential_or_payment_secret_mentioned")
    if security:
        reasons.append("security_incident_signal")
    return {
        "decision": "block_and_review" if sensitive else ("review" if credentials or security else "allow_assisted_response"),
        "requires_human_review": bool(sensitive or credentials or security),
        "block_automated_action": bool(sensitive),
        "reason_codes": reasons,
    }
