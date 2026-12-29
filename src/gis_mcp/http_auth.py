"""Bearer-token authentication for the HTTP and SSE transports."""

from __future__ import annotations

import hmac
import ipaddress
import os
from typing import List, Optional

from starlette.middleware import Middleware
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

DEFAULT_HOST = "127.0.0.1"


def is_loopback_host(host: str) -> bool:
    """Return True when ``host`` only accepts connections from this machine."""
    host = (host or "").strip().strip("[]").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def get_http_host() -> str:
    return (os.getenv("GIS_MCP_HOST") or "").strip() or DEFAULT_HOST


def get_auth_token(host: str) -> Optional[str]:
    """
    Return the configured bearer token.

    A token is required when the server listens beyond the loopback interface,
    unless ``GIS_MCP_ALLOW_UNAUTHENTICATED`` is enabled.
    """
    token = (os.getenv("GIS_MCP_AUTH_TOKEN") or "").strip()
    if token:
        return token

    if is_loopback_host(host):
        return None

    allow = (os.getenv("GIS_MCP_ALLOW_UNAUTHENTICATED") or "").strip().lower()
    if allow in {"1", "true", "yes", "on"}:
        return None

    raise ValueError(
        f"GIS_MCP_AUTH_TOKEN is required when GIS_MCP_HOST is {host}. "
        "Set GIS_MCP_AUTH_TOKEN to a secret value and send it as "
        "'Authorization: Bearer <token>'. To run without authentication "
        "behind your own access controls, set GIS_MCP_ALLOW_UNAUTHENTICATED=1."
    )


class BearerTokenMiddleware:
    """Reject HTTP requests that do not carry the configured bearer token."""

    def __init__(self, app: ASGIApp, token: str):
        if not token:
            raise ValueError("Bearer token must not be empty")
        self.app = app
        self._token = token.encode("utf-8")

    def _authorized(self, scope: Scope) -> bool:
        for name, header in scope.get("headers", []):
            if name.lower() == b"authorization":
                scheme, _, value = header.partition(b" ")
                return scheme.lower() == b"bearer" and hmac.compare_digest(
                    value.strip(), self._token
                )
        return False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not self._authorized(scope):
            response = JSONResponse(
                {"error": "Missing or invalid bearer token"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return
        if scope["type"] == "websocket" and not self._authorized(scope):
            await send({"type": "websocket.close", "code": 1008})
            return
        await self.app(scope, receive, send)


def build_auth_middleware(token: Optional[str]) -> List[Middleware]:
    if not token:
        return []
    return [Middleware(BearerTokenMiddleware, token=token)]
