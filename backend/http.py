"""Shared httpx client (TLS verified via certifi; never disabled)."""
from __future__ import annotations

import httpx

from . import config

_client: httpx.Client | None = None


def client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(
            timeout=httpx.Timeout(60.0, connect=15.0),
            headers={"User-Agent": config.USER_AGENT},
            follow_redirects=True,
            limits=httpx.Limits(max_connections=16),
        )
    return _client
