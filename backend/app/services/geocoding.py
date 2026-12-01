"""Real-world place suggestions while typing a place name (D120).

The backend asks a Photon server (OpenStreetMap data, made for search-as-you-type) so that the
browser never talks to an outside service and the page's CSP stays `'self'`. Answers are
cached in memory for a day, and each user gets `GEOCODER_REQUESTS_PER_MINUTE` lookups.
"""

from __future__ import annotations

import time
import uuid
from collections import OrderedDict, deque
from decimal import Decimal
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.errors import AppError, TooManyRequestsError
from app.schemas.places import PlaceSuggestion

CACHE_SIZE = 1000
CACHE_TTL_SECONDS = 24 * 3600
TIMEOUT_SECONDS = 5.0

_cache: OrderedDict[tuple[str, int], tuple[float, list[PlaceSuggestion]]] = OrderedDict()
_recent: dict[uuid.UUID, deque[float]] = {}
_client: httpx.AsyncClient | None = None


def clear_state() -> None:
    """Forget cached answers and rate-limit windows (tests)."""
    _cache.clear()
    _recent.clear()


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=TIMEOUT_SECONDS)
    return _client


def _throttle(user_id: uuid.UUID) -> None:
    limit = get_settings().geocoder_requests_per_minute
    now = time.monotonic()
    window = _recent.setdefault(user_id, deque())
    while window and now - window[0] >= 60:
        window.popleft()
    if len(window) >= limit:
        raise TooManyRequestsError(max(1, int(60 - (now - window[0])) + 1))
    window.append(now)


def _suggestion(feature: dict[str, Any]) -> PlaceSuggestion | None:
    props = feature.get("properties") or {}
    coords = (feature.get("geometry") or {}).get("coordinates") or []
    name = (props.get("name") or "").strip()
    if not name or len(coords) != 2:
        return None
    country = props.get("country") or None
    # The oblast / voivodeship; a city that is its own region (Київ) has none worth showing.
    region = next(
        (r for r in (props.get("state"), props.get("county")) if r and r not in (name, country)),
        None,
    )
    lon, lat = coords
    return PlaceSuggestion(
        name=name[:300],
        region=region[:200] if region else None,
        country=country[:100] if country else None,
        latitude=round(Decimal(str(lat)), 6),
        longitude=round(Decimal(str(lon)), 6),
        kind=props.get("osm_value") or None,
    )


async def lookup(user_id: uuid.UUID, q: str, limit: int) -> list[PlaceSuggestion]:
    """Places in the world whose name matches `q` (towns, villages, regions, countries)."""
    settings = get_settings()
    url = settings.geocoder_url
    q = " ".join(q.split())
    if not url or len(q) < 2:
        return []
    key = (q.casefold(), limit)
    cached = _cache.get(key)
    if cached and time.monotonic() - cached[0] < CACHE_TTL_SECONDS:
        _cache.move_to_end(key)
        return cached[1]

    _throttle(user_id)
    try:
        resp = await _get_client().get(
            url,
            params={"q": q, "limit": limit * 2, "osm_tag": "place"},
            headers={"User-Agent": f"Korinnia/{settings.app_version} (self-hosted family archive)"},
        )
        resp.raise_for_status()
        features = resp.json().get("features") or []
    except (httpx.HTTPError, ValueError, AttributeError) as exc:
        raise AppError("place_lookup_unavailable", status_code=502) from exc

    seen: set[tuple[str, str | None, str | None]] = set()
    items: list[PlaceSuggestion] = []
    for feature in features:
        s = _suggestion(feature) if isinstance(feature, dict) else None
        if s is None or (s.name, s.region, s.country) in seen:
            continue
        seen.add((s.name, s.region, s.country))
        items.append(s)
        if len(items) == limit:
            break

    _cache[key] = (time.monotonic(), items)
    if len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return items
