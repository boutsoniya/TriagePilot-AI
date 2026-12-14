"""Optional Gemini provider adapter.

The core application has no dependency on a configured model provider. When a
Gemini API key is present, this adapter requests a grounded support draft.
"""
import os

import httpx


def generate_with_gemini(prompt: str) -> str | None:
    """Return model text, or None when Gemini is not configured."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None

    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    if not model:
        model = "gemini-2.5-flash"

    response = httpx.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": api_key},
        json={
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 500},
        },
        timeout=20.0,
    )
    response.raise_for_status()
    payload = response.json()
    candidates = payload.get("candidates") or []
    if not candidates:
        return None
    parts = candidates[0].get("content", {}).get("parts", [])
    text = "\n".join(
        part.get("text", "") for part in parts if isinstance(part.get("text"), str)
    ).strip()
    return text or None
