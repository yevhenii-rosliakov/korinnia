"""Place lookup: real-world place suggestions from Photon / OpenStreetMap (D120)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterator
from typing import Any

import httpx
import pytest

from app.core.config import get_settings
from app.services import geocoding
from tests.conftest import ApiClient
from tests.helpers import Ctx

MakeClient = Callable[[], Awaitable[ApiClient]]


def _feature(name: str, lat: float, lon: float, **props: Any) -> dict[str, Any]:
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": {"name": name, "osm_key": "place", **props},
    }


KYIV = _feature("Київ", 50.4500336, 30.5241361, country="Україна", state="Київ", osm_value="city")
KYIVSKE = _feature(
    "Київське", 48.1, 37.9, country="Україна", state="Донецька область", osm_value="village"
)


@pytest.fixture
def photon(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[httpx.Request]]:
    """A fake Photon server; yields the requests it received."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.params["q"] == "broken":
            return httpx.Response(503)
        return httpx.Response(
            200, json={"type": "FeatureCollection", "features": [KYIV, KYIV, KYIVSKE, {}]}
        )

    geocoding.clear_state()
    monkeypatch.setattr(
        geocoding, "_client", httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    yield requests
    geocoding.clear_state()


async def test_lookup_suggests_places(ctx: Ctx, photon: list[httpx.Request]) -> None:
    resp = await ctx.editor.get(f"{ctx.base}/places/lookup", params={"q": " Київ "})
    assert resp.status_code == 200, resp.text
    assert resp.json() == [
        {
            "name": "Київ",
            "region": None,  # the city is its own region
            "country": "Україна",
            "latitude": "50.450034",
            "longitude": "30.524136",
            "kind": "city",
        },
        {
            "name": "Київське",
            "region": "Донецька область",
            "country": "Україна",
            "latitude": "48.100000",
            "longitude": "37.900000",
            "kind": "village",
        },
    ]
    assert photon[0].url.params["q"] == "Київ"
    assert photon[0].url.params["osm_tag"] == "place"
    assert photon[0].headers["user-agent"].startswith("Korinnia/")

    # Same question again (any case): answered from the cache.
    again = await ctx.editor.get(f"{ctx.base}/places/lookup", params={"q": "київ"})
    assert again.json() == resp.json()
    assert len(photon) == 1


async def test_lookup_limits_and_errors(
    ctx: Ctx, photon: list[httpx.Request], monkeypatch: pytest.MonkeyPatch
) -> None:
    short = await ctx.editor.get(f"{ctx.base}/places/lookup", params={"q": "К"})
    assert short.json() == []
    assert photon == []

    broken = await ctx.editor.get(f"{ctx.base}/places/lookup", params={"q": "broken"})
    assert broken.status_code == 502
    assert broken.json()["code"] == "place_lookup_unavailable"

    monkeypatch.setattr(get_settings(), "geocoder_requests_per_minute", 2)
    assert (await ctx.editor.get(f"{ctx.base}/places/lookup", params={"q": "Львів"})).is_success
    limited = await ctx.editor.get(f"{ctx.base}/places/lookup", params={"q": "Луцьк"})
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) >= 1

    monkeypatch.setattr(get_settings(), "geocoder_url", "")
    off = await ctx.editor.get(f"{ctx.base}/places/lookup", params={"q": "Рівне"})
    assert off.json() == []


async def test_only_editors_look_up(
    ctx: Ctx, make_client: MakeClient, photon: list[httpx.Request]
) -> None:
    stranger = await make_client()
    resp = await stranger.get(f"{ctx.base}/places/lookup", params={"q": "Київ"})
    assert resp.status_code in (401, 403, 404)
    assert photon == []
