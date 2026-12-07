"""Stable operator-facing error codes for source fetch/verify (safe for UI)."""

from lantern.domain.content import PolicyError
from lantern.domain.rsshub_errors import parse_gateway_error_code

# Short labels for logs; UI uses frontend/sourceErrors.ts for full guidance.
RSSHUB_CODES = frozenset(
    {
        "rsshub_unreachable",
        "rsshub_timeout",
        "rsshub_setup_required",
        "rsshub_key_rejected",
        "rsshub_service_unavailable",
        "rsshub_upstream_unavailable",
        "rsshub_http_error",
        "invalid_rsshub_endpoint",
        "rsshub_redirect_forbidden",
        "unexpected_content_type",
        "x_auth_required",
        "telegram_channel_inaccessible",
        "telegram_channel_not_found",
        "social_profile_not_found",
        "social_profile_suspended",
        "social_profile_blocked",
    }
)


def social_http_error(status: int, raw: bytes) -> PolicyError:
    code = parse_gateway_error_code(raw)
    if code == "x_auth_required":
        return PolicyError("x_auth_required")
    if code and code in RSSHUB_CODES:
        return PolicyError(code)
    if code:
        return PolicyError(code)
    if status == 401:
        return PolicyError("rsshub_key_rejected")
    if status == 403:
        return PolicyError("rsshub_key_rejected")
    if status == 503:
        return PolicyError("rsshub_service_unavailable")
    if 400 <= status < 600:
        return PolicyError(f"rsshub_http_{status}")
    return PolicyError("rsshub_http_error")
