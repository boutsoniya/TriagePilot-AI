"""Environment-configured bearer-token authentication and role checks."""
import hmac
import json
import os
from typing import Callable

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

_bearer = HTTPBearer(auto_error=False)
_VALID_ROLES = {"admin", "reviewer", "viewer", "integration"}
_MIN_TOKEN_LENGTH = 32


def _configured_tokens() -> dict:
    raw = os.getenv("TRIAGEPILOT_API_TOKENS", "").strip()
    if not raw:
        raise HTTPException(status_code=503, detail="Operator authentication is not configured")
    try:
        configured = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=503, detail="Operator authentication configuration is invalid") from exc
    if not isinstance(configured, dict) or not configured:
        raise HTTPException(status_code=503, detail="Operator authentication configuration is invalid")

    for token, identity in configured.items():
        if (
            not isinstance(token, str)
            or len(token) < _MIN_TOKEN_LENGTH
            or token.strip() != token
            or not isinstance(identity, dict)
        ):
            raise HTTPException(status_code=503, detail="Operator authentication configuration is invalid")
        subject = identity.get("subject")
        role = identity.get("role")
        tenant_id = identity.get("tenant_id")
        if (
            not isinstance(subject, str) or not subject.strip()
            or role not in _VALID_ROLES
            or not isinstance(tenant_id, str) or not tenant_id.strip()
        ):
            raise HTTPException(status_code=503, detail="Operator authentication configuration is invalid")
    return configured


def require_roles(*allowed_roles: str) -> Callable:
    def dependency(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> dict:
        configured = _configured_tokens()
        if credentials is None or credentials.scheme.lower() != "bearer":
            raise HTTPException(status_code=401, detail="Bearer token required", headers={"WWW-Authenticate": "Bearer"})
        principal = None
        for token, identity in configured.items():
            if hmac.compare_digest(credentials.credentials, token):
                principal = identity
                break
        if not isinstance(principal, dict):
            raise HTTPException(status_code=401, detail="Invalid bearer token", headers={"WWW-Authenticate": "Bearer"})
        if principal["role"] not in allowed_roles:
            raise HTTPException(status_code=403, detail="Insufficient role for this operation")
        return {
            "subject": principal["subject"],
            "role": principal["role"],
            "tenant_id": principal["tenant_id"],
        }
    return dependency
