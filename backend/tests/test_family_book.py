"""The PDF family album (D119): words and dates, eras, layout (photo on the left page, life story
on the right), editions, privacy of living people, limits. PDFs are checked with poppler's
pdfinfo / pdftotext / pdfimages (installed in the backend image for PDF thumbnails)."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import seed as seed_module
from app.core.dates import PartialDate
from app.core.enums import DatePrecision, Language
from app.exporters import book as book_module
from app.exporters.book import branches
from app.exporters.book import cities as cities_module
from app.exporters.book.eras import BY_KEY, era_for, reference_year
from app.exporters.book.text import format_date, inline, localize_year, markdown_blocks
from app.models import AuditLog, User
from app.storage import LocalStorage
from tests.conftest import ApiClient
from tests.helpers import Ctx
from tests.test_living_privacy import Family, family  # noqa: F401 (fixture)
from tests.test_media_api import jpeg, process, upload

D = PartialDate
P = DatePrecision


def _poppler(tool: str, pdf: bytes, tmp_path: Path, *args: str) -> str:
    path = tmp_path / "book.pdf"
    path.write_bytes(pdf)
    out = subprocess.run(  # noqa: S603 (fixed tool names, our own file)
        [tool, *args, str(path), *(["-"] if tool == "pdftotext" else [])],
        capture_output=True,
        check=True,
        text=True,
    )
    return out.stdout


def pages(pdf: bytes, tmp_path: Path) -> list[str]:
    """Text of every page."""
    return _poppler("pdftotext", pdf, tmp_path, "-layout").split("\f")[:-1]


def images(pdf: bytes, tmp_path: Path, *, backgrounds: bool = False) -> list[tuple[int, int, int]]:
    """(page, width, height) of every embedded photo; with `backgrounds`, only the page-sized
    city views (A4 at 120 or 200 dpi)."""
    rows = _poppler("pdfimages", pdf, tmp_path, "-list").splitlines()[2:]
    found = [(int(r.split()[0]), int(r.split()[3]), int(r.split()[4])) for r in rows]
    return [i for i in found if (i[1] in (992, 1654)) == backgrounds]


# --- Words, dates, Markdown, eras ---------------------------------------------------------


def test_dates_in_three_languages() -> None:
    exact = D(1931, 2, 14, P.exact)
    assert format_date(exact, Language.uk) == "14 лютого 1931"
    assert format_date(exact, Language.en) == "February 14, 1931"
    assert format_date(exact, Language.pl) == "14 lutego 1931"
    assert format_date(D(1902, 3, None, P.month), Language.uk) == "березень 1902"
    assert format_date(D(1850, None, None, P.approx), Language.en) == "about 1850"
    assert format_date(D(1914, None, None, P.between, 1918), Language.pl) == "między 1914 a 1918"
    assert format_date(D(precision=P.unknown, phrase="на Великдень"), Language.uk) == (
        "на Великдень"
    )
    assert format_date(None, Language.uk) == ""


def test_markdown_subset() -> None:
    blocks = markdown_blocks(
        "# Дитинство\nРосла в *Полтаві*,\nз [братом](https://x.example).\n\n"
        "- перший\n- другий\n\n> цитата\n\n---\n1914--1918 __not__ **жирне** ![img](a.png)"
    )
    assert [(b.kind, b.text) for b in blocks] == [
        ("h", "Дитинство"),
        ("p", "Росла в __Полтаві__, з братом."),
        ("li", "перший"),
        ("li", "другий"),
        ("quote", "цитата"),
        ("p", "1914\\--1918 \\__not\\__ **жирне**"),
    ]
    assert inline("a_b_c snake_case") == "a_b_c snake_case"
    assert markdown_blocks(None) == []


def test_years_of_city_views_in_three_languages() -> None:
    assert localize_year("c. 1890–1905", Language.uk) == "бл. 1890–1905"
    assert localize_year("before 1917", Language.pl) == "przed 1917"
    assert localize_year("after 1905", Language.uk) == "після 1905"
    assert localize_year("1890s", Language.uk) == "1890-ті"
    assert localize_year("1920s", Language.pl) == "lata 1920."
    assert localize_year("1890s", Language.en) == "1890s"


def test_family_branches() -> None:
    name = branches.branch_name
    assert name("Ковальська") == "Ковальський"
    assert name("Kowalska") == "Kowalski"
    assert name("Петрова") == "Петров"
    assert name("Шевчук") == "Шевчук"
    assert name("Коваленко") == "Коваленко"
    assert name("") is None
    assert name(None) is None
    colors = branches.assign(["Коваленко"] * 5 + ["Шевчук"] * 3 + ["Ткач"] * 2 + [None])
    assert list(colors) == ["Коваленко", "Шевчук"]  # Ткач: too few people for a colour
    assert colors["Коваленко"] == branches.PALETTE[0]
    burgundy = branches.PALETTE[0]
    assert branches.for_era(burgundy, BY_KEY["modern"]) == burgundy
    assert branches.for_era(burgundy, BY_KEY["imperial"]) != burgundy  # softened, browner


def test_era_follows_the_middle_of_a_life() -> None:
    def era(birth: int | None, death: int | None, living: bool = False) -> str:
        return era_for(reference_year(birth, death, living=living, today=2026)).key

    assert era(1820, 1878) == "imperial"
    assert era(1860, 1925) == "nouveau"
    assert era(1898, 1960) == "deco"
    assert era(1930, 2001) == "album"
    assert era(1985, None, living=True) == "modern"
    assert era(1900, None) == "deco"  # dead, death date unknown: birth + 30
    assert era(None, 1900) == "imperial"
    assert era(None, None) == "timeless"


# --- The book through the API -------------------------------------------------------------


async def test_demo_family_book_layout_and_languages(
    make_user: Any,
    make_client: Any,
    session: AsyncSession,
    local_storage: LocalStorage,
    tmp_path: Path,
) -> None:
    owner = await make_user("owner@example.com")
    tree = await seed_module.seed(session, owner, storage=local_storage, portraits=False)
    assert tree is not None
    c: ApiClient = await make_client()
    await c.login("owner@example.com")
    url = f"/api/v1/trees/{tree.id}/export/book"

    resp = await c.get(url, params={"all": "true", "lang": "en"})
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "application/pdf"
    assert "attachment" in resp.headers["content-disposition"]
    assert resp.headers["content-disposition"].endswith(".pdf")
    assert resp.content.startswith(b"%PDF")
    text = pages(resp.content, tmp_path)
    assert "Family album" in text[0]
    # Contents (with the branch legend) end so that the colophon after them is a right-hand
    # (odd) page; the cover's back stays empty when the contents need an even number of pages.
    toc = next(i for i, t in enumerate(text) if "Contents" in t)
    colophon = next(i for i, t in enumerate(text) if "People in this album" in t)
    assert (colophon + 1) % 2 == 1
    assert toc in (1, 2)
    contents = "\n".join(text[toc:colophon])
    assert len(re.findall(r"\s\d+\s*$", contents, re.M)) == len(seed_module.PEOPLE)
    # Every person's spread: name on a right-hand (odd) page, the page before it is left.
    halyna = next(i for i, t in enumerate(text) if t.lstrip().startswith("Галина Йосипівна"))
    assert (halyna + 1) % 2 == 1
    assert "February 14, 1923" in text[halyna]
    assert "PARENTS" in text[halyna]
    assert "CHILDREN" in text[halyna]

    resp = await c.get(url, params={"all": "true", "order": "name", "lang": "pl"})
    text = pages(resp.content, tmp_path)
    assert "Album rodzinny" in text[0]
    assert "Spis treści" in "\n".join(text[1:4])
    assert "GAŁĘZIE RODU" in "\n".join(text[1:4])

    # Without "all" only people with a photo or a life story (every demo person has one).
    assert (await c.get(url)).status_code == 200
    entry = await session.scalar(
        select(AuditLog).where(AuditLog.action == "tree.export").order_by(AuditLog.id.desc())
    )
    assert entry is not None
    assert entry.after is not None
    assert entry.after["format"] == "book"


async def test_photo_on_the_left_page_and_print_quality(
    ctx: Ctx, session: AsyncSession, local_storage: LocalStorage, tmp_path: Path
) -> None:
    person = await ctx.person(
        "Степан",
        birth={"date": {"year": 1890}},
        death={"date": {"year": 1944}},
        biography="Коваль у **Сорочинцях**.",
    )
    media = (await upload(ctx, "big.jpg", jpeg(3000, 2000))).json()
    await process(session, local_storage, media["id"])
    resp = await ctx.editor.patch(
        f"{ctx.base}/persons/{person['id']}", json={"primary_photo_id": media["id"]}
    )
    assert resp.status_code == 200, resp.text
    await ctx.person("Без", last="Історії")  # no photo, no story: left out by default

    view = await ctx.editor.get(f"{ctx.base}/export/book", params={"edition": "view"})
    printed = await ctx.editor.get(f"{ctx.base}/export/book", params={"edition": "print"})
    assert view.status_code == printed.status_code == 200
    assert "-album-print.pdf" in printed.headers["content-disposition"]
    text = pages(view.content, tmp_path)
    story = next(i for i, t in enumerate(text) if "Коваль у Сорочинцях" in t)
    assert (story + 1) % 2 == 1  # the story on a right-hand page …
    [(page, w_view, _)] = images(view.content, tmp_path)
    assert page == story  # … the photo on the left page before it (1-based page = index)
    [(_, w_print, _)] = images(printed.content, tmp_path)
    # Screen: from the 2048 px web version at ≈150 dpi; print: the original at 300 dpi.
    assert w_view <= 1400 < w_print
    assert not any("Без Історії" in t for t in text)
    # The era's faint background pattern is drawn see-through (an ExtGState with opacity).
    assert b"/ca 0.07" in view.content


async def test_living_people_and_hidden_photos(
    family: Family,  # noqa: F811
    tmp_path: Path,
) -> None:
    f = family
    await f.ctx.editor.patch(
        f"{f.base}/persons/{f.deceased['id']}", json={"primary_photo_id": f.family_photo}
    )
    await f.set_privacy(living_privacy="viewers_and_share_links")
    viewer = await f.readers["viewer"].get(f"{f.base}/export/book")
    assert viewer.status_code == 200, viewer.text
    text = "\n".join(pages(viewer.content, tmp_path))
    assert "Вчителька." in text
    assert "Працює в Києві." not in text
    assert "Лікарка" not in text
    assert images(viewer.content, tmp_path) == []  # the family photo shows Olena too

    full = await f.readers["editor"].get(f"{f.base}/export/book")
    text = "\n".join(pages(full.content, tmp_path))
    assert "Працює в Києві." in text
    assert len(images(full.content, tmp_path)) == 2
    no_living = await f.readers["editor"].get(f"{f.base}/export/book", params={"living": "false"})
    assert "Працює в Києві." not in "\n".join(pages(no_living.content, tmp_path))


async def test_empty_and_too_large(
    ctx: Ctx, session: AsyncSession, local_storage: LocalStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    resp = await ctx.editor.get(f"{ctx.base}/export/book")
    assert (resp.status_code, resp.json()["code"]) == (422, "book_empty")
    person = await ctx.person("Марія")
    media = (await upload(ctx, "m.jpg", jpeg(80, 60))).json()
    await process(session, local_storage, media["id"])
    await ctx.editor.patch(
        f"{ctx.base}/persons/{person['id']}", json={"primary_photo_id": media["id"]}
    )
    monkeypatch.setitem(book_module.MAX_PHOTOS, book_module.Edition.print, 0)
    resp = await ctx.editor.get(f"{ctx.base}/export/book", params={"edition": "print"})
    assert resp.status_code == 422
    assert resp.json()["code"] == "book_too_large"
    assert (await ctx.editor.get(f"{ctx.base}/export/book")).status_code == 200


async def test_permissions(ctx: Ctx, make_client: Any, make_user: Any) -> None:
    stranger: User = await make_user("stranger@example.com")
    assert stranger
    c = await make_client()
    await c.login("stranger@example.com")
    assert (await c.get(f"{ctx.base}/export/book")).status_code in (403, 404)


# --- City views ---------------------------------------------------------------------------


@pytest.fixture
def fake_cities(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A catalogue of two cities, one with a (generated) view."""
    import json

    from PIL import Image, ImageDraw

    folder = tmp_path / "cities"
    folder.mkdir()
    catalogue = [
        {"key": "kyiv", "country": "ua", "names": {"uk": "Київ", "pl": "Kijów", "en": "Kyiv"},
         "aliases": ["Киев", "Kiev"], "regions": ["київськ"], "lat": 50.4501, "lon": 30.5234},
        {"key": "lviv", "country": "ua", "names": {"uk": "Львів", "pl": "Lwów", "en": "Lviv"},
         "aliases": ["Lemberg"], "lat": 49.8397, "lon": 24.0297},
    ]  # fmt: skip
    (folder / "cities.json").write_text(json.dumps(catalogue), "utf-8")
    view = Image.new("L", (900, 500), 230)
    ImageDraw.Draw(view).rectangle((300, 150, 600, 500), fill=20)
    view.save(folder / "kyiv.jpg")
    credits = [
        {"key": "kyiv", "file": "kyiv.jpg", "year": "c. 1910", "artist": "Unknown",
         "license": "Public domain", "source": "https://commons.example/File:K.jpg",
         "landmark": {"uk": "Софійський собор", "en": "St Sophia Cathedral",
                      "pl": "Sobór Mądrości Bożej"}},
    ]  # fmt: skip
    (folder / "credits-ua.json").write_text(json.dumps(credits), "utf-8")
    monkeypatch.setattr(cities_module, "DIR", folder)
    _clear_city_caches()
    yield folder
    _clear_city_caches()


def _clear_city_caches() -> None:
    cities_module.cities.cache_clear()
    cities_module._by_name.cache_clear()
    cities_module._by_region.cache_clear()


def test_places_match_the_nearest_city_or_by_name(fake_cities: Path) -> None:
    match = cities_module.match
    assert [c.key for c in cities_module.cities()] == ["kyiv"]  # Lviv has no view
    assert match(["Бровари"], 50.51, 30.79).key == "kyiv"  # type: ignore[union-attr]  # 20 km
    assert match(["Біла Церква"], 49.80, 30.11) is None  # 79 km: too far
    assert match(["Lwów"], 49.84, 24.03) is None
    assert match(["м. Київ, Київська губернія"], None, None).key == "kyiv"  # type: ignore[union-attr]
    assert match(["Невідоме", "Kiev"], None, None).key == "kyiv"  # type: ignore[union-attr]
    assert match(["Полтава"], None, None) is None
    # Farther than 60 km or unknown by name: the main city of the region.
    assert match(["Біла Церква"], 49.80, 30.11, ["Київська область"]).key == "kyiv"  # type: ignore[union-attr]
    assert match(["Село, Васильківський повіт, Київська губернія"], None, None,
                 ["Васильківський повіт", "Київська губернія"]).key == "kyiv"  # type: ignore[union-attr]  # fmt: skip
    assert match(["Невідоме"], None, None, ["Полтавська область"]) is None


def test_real_catalogue_regions() -> None:
    """Every regional centre of the shipped catalogue, longest region name first."""

    def key(*texts: str) -> str | None:
        city = cities_module.by_region(texts)
        return city.key if city else None

    assert key("Полтавська область") == "poltava"
    assert key("Миргородський повіт", "Полтавська губернія") == "poltava"
    assert key("województwo zachodniopomorskie") == "szczecin"
    assert key("województwo pomorskie") == "gdansk"
    assert key("Kujawsko-Pomorskie") == "bydgoszcz"
    assert key("Dolnośląskie") == "wroclaw"
    assert key("województwo śląskie") == "katowice"
    assert key("województwo lwowskie") == "lviv"
    assert key("Volyn Oblast") == "lutsk"
    assert key("Автономна Республіка Крим") == "simferopol"
    assert key("Ontario") is None


async def test_city_view_behind_the_pages_and_credits(
    fake_cities: Path, ctx: Ctx, tmp_path: Path
) -> None:
    kyiv = await ctx.place("Київ", latitude=50.45, longitude=30.52)
    village = await ctx.place("Сорочинці", latitude=50.02, longitude=33.94)
    await ctx.person("Ганна", birth={"date": {"year": 1901}, "place_id": kyiv["id"]},
                     death={"date": {"year": 1970}}, biography="Киянка.")  # fmt: skip
    await ctx.person("Петро", birth={"date": {"year": 1899}, "place_id": village["id"]},
                     biography="Із села.")  # fmt: skip
    resp = await ctx.editor.get(f"{ctx.base}/export/book", params={"lang": "uk"})
    assert resp.status_code == 200, resp.text
    text = pages(resp.content, tmp_path)
    hanna = next(i for i, t in enumerate(text) if "Киянка." in t)
    petro = next(i for i, t in enumerate(text) if "Із села." in t)
    caption = "Тло: Софійський собор, Київ, бл. 1910"
    assert caption in text[hanna]
    assert caption in text[hanna - 1]  # the photo (here: initials) page too
    assert caption not in text[petro]  # no city within 60 km: the era's pattern
    assert "Види міст" in text[-1]
    assert "https://commons.example/File:K.jpg" in text[-1]
    # One page-sized background image, embedded once for both pages (screen: 120 dpi).
    backgrounds = images(resp.content, tmp_path, backgrounds=True)
    assert [p for p, _, _ in backgrounds] == [hanna, hanna + 1]
