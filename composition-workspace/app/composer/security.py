"""BIQOS identity/access conventions, tenant enforcement, and secret redaction."""

from __future__ import annotations

import hashlib
import hmac
import os
from typing import Any, Optional

from fastapi import HTTPException, Request

from app.composer.contracts import PolicyContext

SENSITIVE_KEY_MARKERS = (
    "secret",
    "token",
    "password",
    "passwd",
    "api_key",
    "apikey",
    "authorization",
    "private_key",
    "credential",
)


def redact_secrets(value: Any) -> Any:
    """Recursively redact sensitive keys so secrets never appear in logs or exports."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for k, v in value.items():
            key_l = str(k).lower()
            if any(marker in key_l for marker in SENSITIVE_KEY_MARKERS):
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = redact_secrets(v)
        return cleaned
    if isinstance(value, list):
        return [redact_secrets(item) for item in value]
    return value


def resolve_biqos_context(
    request: Request,
    body_policy: PolicyContext,
    body_actor: str,
) -> tuple[PolicyContext, str, str]:
    """Resolve PolicyContext and actor using BIQOS auth conventions.

    Modes (env BIQOS_AUTH_MODE):
      - "local" (default): uses body policy/actor; still enforces X-BIQOS-Tenant header
        consistency if provided.
      - "trusted_gateway": requires X-BIQOS-Actor and X-BIQOS-Tenant headers and
        derives permissions from X-BIQOS-Permissions (comma-separated), never trusting
        client-supplied permissions.
      - "hmac": requires valid HMAC-SHA256 signature in X-BIQOS-Signature over
        "actor:tenant:jurisdiction:permissions" using BIQOS_SHARED_SECRET.
    """
    mode = os.getenv("BIQOS_AUTH_MODE", "local").strip().lower() or "local"
    header_actor = request.headers.get("X-BIQOS-Actor", "").strip()
    header_tenant = request.headers.get("X-BIQOS-Tenant", "").strip()
    header_jurisdiction = request.headers.get("X-BIQOS-Jurisdiction", "").strip()
    header_perms_raw = request.headers.get("X-BIQOS-Permissions", "").strip()
    header_sig = request.headers.get("X-BIQOS-Signature", "").strip()

    if mode == "local":
        if header_tenant and header_tenant != body_policy.tenant_id:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "TENANT_BOUNDARY_VIOLATION",
                    "message": (
                        f"Header tenant '{header_tenant}' does not match requested "
                        f"tenant '{body_policy.tenant_id}'."
                    ),
                },
            )
        return body_policy, header_actor or body_actor, "local_policy_context"

    if not header_actor or not header_tenant:
        raise HTTPException(
            status_code=401,
            detail={
                "code": "BIQOS_IDENTITY_REQUIRED",
                "message": "BIQOS identity headers (X-BIQOS-Actor, X-BIQOS-Tenant) are required.",
            },
        )

    if mode == "hmac":
        secret = os.getenv("BIQOS_SHARED_SECRET", "").strip()
        if not secret:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "BIQOS_AUTH_UNCONFIGURED",
                    "message": "BIQOS_SHARED_SECRET is not configured for HMAC mode.",
                },
            )
        canonical = (
            f"{header_actor}:{header_tenant}:"
            f"{header_jurisdiction or 'global'}:{header_perms_raw}"
        )
        expected = hmac.new(
            secret.encode("utf-8"),
            canonical.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        if not header_sig or not hmac.compare_digest(expected, header_sig):
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "BIQOS_SIGNATURE_INVALID",
                    "message": "Invalid or missing X-BIQOS-Signature.",
                },
            )
    elif mode != "trusted_gateway":
        raise HTTPException(
            status_code=500,
            detail={
                "code": "BIQOS_AUTH_MODE_INVALID",
                "message": f"Unsupported BIQOS_AUTH_MODE '{mode}'.",
            },
        )

    if body_policy.tenant_id not in ("default", header_tenant):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "TENANT_BOUNDARY_VIOLATION",
                "message": (
                    f"Cross-tenant request denied: authenticated tenant is "
                    f"'{header_tenant}', requested '{body_policy.tenant_id}'."
                ),
            },
        )

    granted_perms = sorted(
        {p.strip() for p in header_perms_raw.split(",") if p.strip()}
    )
    resolved_policy = PolicyContext(
        tenant_id=header_tenant,
        jurisdiction=header_jurisdiction or body_policy.jurisdiction,
        granted_permissions=granted_perms,
        allowed_layers=body_policy.allowed_layers,
        excluded_capability_ids=body_policy.excluded_capability_ids,
        allow_deprecated=body_policy.allow_deprecated,
    )
    return resolved_policy, header_actor, f"biqos_{mode}"
