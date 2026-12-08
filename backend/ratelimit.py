"""Simple in-memory sliding-window rate limiter (per client IP and bucket)."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

_lock = threading.Lock()
_hits: dict[tuple[str, str], deque] = defaultdict(deque)

LIMITS = {  # bucket -> (max requests, window seconds)
    "ingest": (10, 60),
    "places": (30, 60),
    "regions": (12, 60),
}


def check(bucket: str, client_ip: str) -> float:
    """Return 0 if allowed, else seconds to wait."""
    limit, window = LIMITS[bucket]
    now = time.monotonic()
    with _lock:
        q = _hits[(bucket, client_ip)]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            return window - (now - q[0])
        q.append(now)
    return 0.0


def reset() -> None:
    with _lock:
        _hits.clear()
