"""City views behind the album's pages (D119): a vintage, public-domain view of a big city of
Ukraine or Poland, shown almost transparent behind the pages of a person born or living there.

`cities.json` lists the cities (names in uk / pl / en, historical names, coordinates); each
`credits-*.json` names the image chosen for a city (`<key>.jpg`, greyscale), its landmark,
author, licence and Wikimedia Commons page. A city without an image is never matched.

A place matches the nearest city within MAX_KM of its coordinates, or a city by name (current
or historical, any language) when it has no coordinates; failing both, the main city of its
region — the oblast, voivodeship or historical gubernia named in its region field or in the
later parts of its full or historical names ("Великі Сорочинці, Миргородський повіт,
Полтавська губернія" → Poltava).
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

DIR = Path(__file__).parent
MAX_KM = 60.0


@dataclass(frozen=True, slots=True)
class City:
    key: str
    names: dict[str, str]  # uk / pl / en
    aliases: tuple[str, ...]
    regions: tuple[str, ...]  # lower-case parts of its region's names (regional centres only)
    lat: float
    lon: float
    image: Path
    landmark: dict[str, str]
    year: str | None
    artist: str
    license: str
    source: str


def _norm(name: str) -> str:
    """'м. Київ, Київська обл.' → 'київ'."""
    first = name.split(",")[0].casefold().strip()
    first = re.sub(r"^(м\.|місто|г\.|город|miasto|city of)\s*", "", first)
    return re.sub(r"\s+", " ", first.replace("’", "'").replace("ʼ", "'")).strip()


@cache
def cities() -> tuple[City, ...]:
    """Cities that have a background image."""
    catalogue = {c["key"]: c for c in json.loads((DIR / "cities.json").read_text("utf-8"))}
    result = []
    for credits in sorted(DIR.glob("credits-*.json")):
        for item in json.loads(credits.read_text("utf-8")):
            c = catalogue.get(item["key"])
            image = DIR / item["file"]
            if c is None or not image.is_file():
                continue
            result.append(
                City(
                    key=c["key"],
                    names=c["names"],
                    aliases=tuple(c.get("aliases", [])),
                    regions=tuple(c.get("regions", [])),
                    lat=c["lat"],
                    lon=c["lon"],
                    image=image,
                    landmark=item["landmark"],
                    year=item.get("year"),
                    artist=item.get("artist") or "Unknown",
                    license=item["license"],
                    source=item["source"],
                )
            )
    return tuple(sorted(result, key=lambda c: c.key))


@cache
def _by_name() -> dict[str, City]:
    index: dict[str, City] = {}
    for c in cities():
        for name in (*c.names.values(), *c.aliases):
            index.setdefault(_norm(name), c)
    return index


@cache
def _by_region() -> tuple[tuple[str, City], ...]:
    """(region stem, city), longest stem first: "zachodniopomorsk" before "pomorskie"."""
    pairs = [(stem.casefold(), c) for c in cities() for stem in c.regions]
    return tuple(sorted(pairs, key=lambda p: -len(p[0])))


def by_region(texts: Iterable[str]) -> City | None:
    """The main city of the first region named in `texts`."""
    for text in texts:
        folded = text.casefold().replace("’", "'").replace("ʼ", "'")
        for stem, city in _by_region():
            if stem in folded:
                return city
    return None


def by_key(key: str) -> City | None:
    return next((c for c in cities() if c.key == key), None)


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def match(
    names: Iterable[str],
    lat: float | None,
    lon: float | None,
    regions: Iterable[str] = (),
) -> City | None:
    """The city for a place: nearest within MAX_KM, or by any of its names (only without
    coordinates), else the main city of its region."""
    if lat is not None and lon is not None:
        best = min(cities(), key=lambda c: distance_km(lat, lon, c.lat, c.lon), default=None)
        if best is not None and distance_km(lat, lon, best.lat, best.lon) <= MAX_KM:
            return best
    else:
        index = _by_name()
        found = next((index[n] for n in map(_norm, names) if n in index), None)
        if found is not None:
            return found
    return by_region(regions)
