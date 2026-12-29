"""Signed session cookies, so browsers never need to hold API_TOKEN itself."""

import hashlib
import hmac

SESSION_COOKIE = "contextgrid_session"
SESSION_SECONDS = 30 * 24 * 60 * 60


def _sign(expires: str, api_token: str) -> str:
    """Return the signature binding an expiry time to the current API token."""
    message = f"contextgrid-session:{expires}".encode()
    return hmac.new(api_token.encode(), message, hashlib.sha256).hexdigest()


def create_session(api_token: str, now: float) -> str:
    """Return a cookie value valid for SESSION_SECONDS or until API_TOKEN changes."""
    expires = str(int(now) + SESSION_SECONDS)
    return f"{expires}.{_sign(expires, api_token)}"


def is_valid_session(value: str, api_token: str, now: float) -> bool:
    """Return True when the cookie was signed with this token and has not expired."""
    expires, _, signature = value.partition(".")
    if not hmac.compare_digest(signature.encode(), _sign(expires, api_token).encode()):
        return False
    return now < int(expires)


def is_correct_token(candidate: str, api_token: str) -> bool:
    """Compare a submitted token with API_TOKEN in constant time."""
    return hmac.compare_digest(candidate.strip().encode(), api_token.strip().encode())
