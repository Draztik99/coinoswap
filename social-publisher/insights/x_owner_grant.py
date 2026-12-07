"""Read-only X owner token lifecycle, independent of all publishing workflows.

No file writes, logging, environment mutation, or scheduling. The caller must
hold an exclusive refresh lock and durably save the rotated grant to private
storage before releasing the lock or issuing any further X requests.
"""
from datetime import datetime, timedelta, timezone
from x_owner_probe import SCOPE, authorize_grant, request_json

OFFLINE_SCOPE = SCOPE + " offline.access"
TOKEN_URL = "https://api.x.com/2/oauth2/token"

def validate_grant(payload, now, *, previous_scope=None):
    if not isinstance(payload, dict):
        raise ValueError("Invalid grant")
    if now.tzinfo is None:
        raise ValueError("Timezone required")
    scope = payload.get("scope", previous_scope)
    if not isinstance(scope, str) or set(scope.split()) != set(OFFLINE_SCOPE.split()):
        raise ValueError("Unexpected token scopes")
    for field in ("access_token", "refresh_token"):
        value = payload.get(field)
        if not isinstance(value, str) or not value or len(value) > 8192 or any(c.isspace() for c in value):
            raise ValueError("Missing or invalid token")
    if payload.get("token_type", "").lower() != "bearer":
        raise ValueError("Unexpected token type")
    seconds = payload.get("expires_in")
    if type(seconds) is not int or not 0 < seconds <= 86400:
        raise ValueError("Invalid token lifetime")
    return dict(access_token=payload["access_token"], refresh_token=payload["refresh_token"],
                scope=OFFLINE_SCOPE, expires_at=(now + timedelta(seconds=seconds)).isoformat())

def initial_grant(client_id, *, authorizer=authorize_grant):
    """Interactive only; caller must immediately store returned grant securely."""
    payload = authorizer(client_id, OFFLINE_SCOPE)
    return validate_grant(payload, datetime.now(timezone.utc))

def renew_grant(client_id, grant, *, reader=request_json, clock=lambda: datetime.now(timezone.utc)):
    """One refresh request only, no automatic retry or old-token fallback.

    Intended for the existing Native App (public client). Do not use this
    function with a confidential client. The storage layer must serialize
    refreshes, and fail closed if durable replacement of a grant fails.
    """
    if set(grant.get("scope", "").split()) != set(OFFLINE_SCOPE.split()):
        raise ValueError("Offline read-only grant required")
    token = grant.get("refresh_token")
    if not isinstance(token, str) or not token or len(token) > 8192 or any(c.isspace() for c in token):
        raise ValueError("Refresh credential unavailable")
    payload = reader(TOKEN_URL, data=dict(grant_type="refresh_token",
                                         client_id=client_id, refresh_token=token))
    return validate_grant(payload, clock(), previous_scope=grant["scope"])

def renewal_due(grant, now, margin_seconds=300):
    expiry = datetime.fromisoformat(grant["expires_at"])
    if expiry.tzinfo is None or now.tzinfo is None:
        raise ValueError("Timezone required")
    return now + timedelta(seconds=margin_seconds) >= expiry
