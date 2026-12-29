"""ASGI middleware that keeps other websites from driving the local servers."""

import ipaddress
import os
from typing import List, Optional, Sequence
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def allowed_hosts_from_env() -> List[str]:
    """Return the extra hostnames listed in ``ALLOWED_HOSTS`` (comma-separated)."""
    return [h.strip() for h in os.getenv("ALLOWED_HOSTS", "").split(",") if h.strip()]


def _hostname(host_header: str) -> Optional[str]:
    """Return the lowercase hostname from a Host header, or None if malformed."""
    try:
        parsed = urlsplit("//" + host_header)
        parsed.port  # Raises ValueError when the port is invalid.
    except ValueError:
        return None
    if parsed.netloc != host_header or "@" in host_header:
        return None
    return parsed.hostname


def is_allowed_host(host_header: str, allowed_hosts: Sequence[str]) -> bool:
    """
    Return True when a Host header cannot be the result of DNS rebinding.

    Rebinding needs a domain name the attacker controls, so ``localhost`` and
    IP literals are always safe. Any other name must be listed explicitly.
    """
    hostname = _hostname(host_header)
    if not hostname:
        return False
    if hostname == "localhost" or hostname in {h.lower() for h in allowed_hosts}:
        return True
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        return False
    return True


def is_allowed_origin(
    origin: Optional[str], host_header: str, allowed_origins: Sequence[str]
) -> bool:
    """
    Return True when a state-changing request may come from ``origin``.

    A missing Origin is accepted because non-browser clients (CLI, curl) do not
    send one, while browsers attach it to cross-site writes.
    """
    if origin is None or origin in allowed_origins:
        return True
    scheme, separator, authority = origin.partition("://")
    return (
        bool(separator)
        and scheme in ("http", "https")
        and authority.lower() == host_header.lower()
    )


class RequestGuardMiddleware:
    """Reject unknown Host headers, and state changes sent by foreign origins."""

    def __init__(
        self,
        app: ASGIApp,
        allowed_hosts: Sequence[str] = (),
        allowed_origins: Sequence[str] = (),
    ) -> None:
        """
        Args:
            app: ASGI application.
            allowed_hosts: Hostnames accepted besides localhost and IP literals.
            allowed_origins: Origins accepted besides the app's own.
        """
        self.app = app
        self.allowed_hosts = tuple(allowed_hosts)
        self.allowed_origins = tuple(allowed_origins)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Validate the request before any other middleware or route runs."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        host = headers.get("host", "")
        if not is_allowed_host(host, self.allowed_hosts):
            response = JSONResponse(
                status_code=400,
                content={"detail": "Host not allowed. Add it to ALLOWED_HOSTS to use this name."},
            )
            await response(scope, receive, send)
            return

        if scope["method"] not in _SAFE_METHODS and not is_allowed_origin(
            headers.get("origin"), host, self.allowed_origins
        ):
            response = JSONResponse(
                status_code=403, content={"detail": "Cross-origin request blocked."}
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)
