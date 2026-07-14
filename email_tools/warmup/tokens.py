"""HMAC-signed unsubscribe token helpers.

Every warm-up email includes a signed one-click unsubscribe URL so recipients
can opt out even though we send via the individual /emails API rather than
Resend Broadcasts (which would inject the link automatically).

Required env vars:
  WARMUP_BASE_URL             - base URL of the Vercel deployment, e.g.
                                https://your-project.vercel.app
  WARMUP_UNSUBSCRIBE_SECRET   - long random secret for signing tokens
                                (generate with: openssl rand -hex 32)

When either variable is absent the helpers return None so that emails still
send; the unsubscribe link and List-Unsubscribe header are simply omitted.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os


def make_unsubscribe_url(email: str) -> str | None:
    """Return a signed unsubscribe URL for *email*, or None if not configured."""
    base_url = os.environ.get("WARMUP_BASE_URL", "").rstrip("/")
    secret = os.environ.get("WARMUP_UNSUBSCRIBE_SECRET", "")
    if not base_url or not secret:
        return None
    normalised = email.strip().lower()
    sig = hmac.new(secret.encode(), normalised.encode(), hashlib.sha256).hexdigest()
    encoded = base64.urlsafe_b64encode(normalised.encode()).decode().rstrip("=")
    return f"{base_url}/api/warmup/unsubscribe?e={encoded}&sig={sig}"


def decode_unsubscribe_token(encoded: str, sig: str) -> str | None:
    """Verify the HMAC signature and return the email address, or None if invalid."""
    secret = os.environ.get("WARMUP_UNSUBSCRIBE_SECRET", "")
    if not secret:
        return None
    padded = encoded + "=" * (-len(encoded) % 4)
    try:
        email = base64.urlsafe_b64decode(padded.encode()).decode().strip().lower()
    except Exception:
        return None
    expected = hmac.new(secret.encode(), email.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        return None
    return email
