"""Strip signed-URL secrets (Azure SAS tokens) from any text before it is stored,
logged or returned. GDAL/rasterio error strings can contain the full signed URL."""
from __future__ import annotations

import re

# Query strings on http(s) URLs (also inside /vsicurl/https://...?...).
_URL_QUERY = re.compile(r"(https?://[^\s?'\"<>]*)\?[^\s'\"<>]*", re.IGNORECASE)
# A bare "?key=value&..." left over without a scheme.
_BARE_QUERY = re.compile(r"\?[\w.%-]+(?:=|%3[Dd])[^\s'\"<>]*")
# SAS-style fragments, plain or URL-encoded, wherever they appear.
_SAS_FRAGMENT = re.compile(
    r"\b(?:sig|se|st|sp|sv|sr|spr|skoid|sktid|skt|ske|sks|skv|sip|si|token)"
    r"(?:=|%3[Dd])[^&\s'\"<>]*", re.IGNORECASE)


def redact(text: object) -> str:
    s = str(text)
    s = _URL_QUERY.sub(r"\1", s)
    s = _BARE_QUERY.sub("", s)
    return _SAS_FRAGMENT.sub("[redacted]", s)
