"""Configuration: paths, ports, optional .env. Works with no .env at all."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Tiny KEY=VALUE parser; real environment variables win."""
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv(ROOT / ".env")

HOST = os.environ.get("SEI_HOST", "127.0.0.1")
API_PORT = int(os.environ.get("SEI_API_PORT", "8112"))
FRONTEND_PORT = int(os.environ.get("SEI_FRONTEND_PORT", "5112"))
DB_PATH = Path(os.environ.get("SEI_DB_PATH", str(ROOT / "data" / "app.sqlite")))
LOG_PATH = Path(os.environ.get("SEI_LOG_PATH", str(ROOT / "logs" / "app.log")))
LOG_LEVEL = os.environ.get("SEI_LOG_LEVEL", "INFO").upper()
CORS_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        "SEI_CORS_ORIGINS",
        f"http://localhost:{FRONTEND_PORT},http://127.0.0.1:{FRONTEND_PORT}",
    ).split(",")
    if o.strip()
]
USER_AGENT = os.environ.get(
    "SEI_USER_AGENT", "satellite-economic-intelligence/0.1 (local research app)"
)

PC_STAC_SEARCH = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
PC_STAC_COLLECTION = "https://planetarycomputer.microsoft.com/api/stac/v1/collections/hrea"
PC_TOKEN_URL = "https://planetarycomputer.microsoft.com/api/sas/v1/token/hrea"
PC_TILE_TEMPLATE = (
    "https://planetarycomputer.microsoft.com/api/data/v1/collections/hrea/items/"
    "{item_id}/tiles/WebMercatorQuad/{{z}}/{{x}}/{{y}}@1x"
    "?assets=light-composite&colormap_name=magma&rescale=0.9,4"
)
WB_BASE = "https://api.worldbank.org/v2"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

YEAR_MIN, YEAR_MAX = 2012, 2019
MAX_BBOX_DEG = 5.0
STARTER_SET = "KEN TZA UGA RWA ETH GHA NGA SEN ZMB BGD NPL VNM".split()

DEFAULT_SETTINGS = {
    "lit_threshold": 0.05,
    "default_indicator": "NY.GDP.MKTP.KD",
    "default_metric": "excess_light",
    "holdout_seed": 42,
}
METRICS = ("mean_light", "excess_light", "lit_area_km2")


def validate_config() -> list[str]:
    """Return a list of problems (empty means OK)."""
    problems: list[str] = []
    for name, port in (("SEI_API_PORT", API_PORT), ("SEI_FRONTEND_PORT", FRONTEND_PORT)):
        if not (1024 <= port <= 65535):
            problems.append(f"{name}={port} is outside 1024..65535")
    for p in (DB_PATH.parent, LOG_PATH.parent):
        try:
            p.mkdir(parents=True, exist_ok=True)
            # A unique, already-unlinked temp file per call: concurrent callers cannot collide.
            with tempfile.TemporaryFile(dir=p) as probe:
                probe.write(b"x")
        except OSError as e:
            problems.append(f"directory {p} is not writable: {e}")
    if not CORS_ORIGINS:
        problems.append("SEI_CORS_ORIGINS is empty")
    return problems
