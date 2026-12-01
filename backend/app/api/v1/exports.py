"""Exports of a tree: GEDCOM 5.5.1 and the PDF family book (more formats come with the family
archive, phase 11)."""

from __future__ import annotations

import re
from datetime import date
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Response

from app.api.deps import ActorDep, SessionDep, TreeViewer, VisibilityDep
from app.core.config import get_settings
from app.core.enums import Language
from app.exporters.book import Edition, build_book
from app.exporters.gedcom import export_tree
from app.services import audit
from app.services.search_text import transliterate_uk
from app.storage import Storage, get_storage

router = APIRouter(prefix="/trees/{tree_id}/export", tags=["exports"])


def _file_name(tree_name: str, suffix: str = ".ged") -> str:
    base = re.sub(r'[\\/:*?"<>|]+', "", tree_name).strip()
    base = re.sub(r"\s+", "-", base)[:80] or "tree"
    return f"{base}-{date.today().isoformat()}{suffix}"


def _attachment(name: str, fallback: str) -> str:
    # Browsers without RFC 5987 support get a transliterated name ("rodyna-kovalenkiv-…").
    ascii_name = transliterate_uk(name).encode("ascii", "ignore").decode() or fallback
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"


@router.get("/gedcom", response_class=Response)
async def export_gedcom(
    access: TreeViewer,
    session: SessionDep,
    actor: ActorDep,
    seen: VisibilityDep,
    living: Annotated[bool, Query(description="False: living people only as 'Living'")] = True,
) -> Response:
    """The tree as a GEDCOM 5.5.1 file (UTF-8). With `living=false` living people keep their
    place in the family but appear as "Living <surname>", without dates, notes or sources.
    Readers who see only the basics of living people always get that version."""
    tree = access.tree
    living = living and not seen.restricted
    text = await export_tree(
        session,
        tree,
        hide_living=not living,
        app_version=get_settings().app_version,
        submitter=actor.user.display_name if actor.user else None,
    )
    audit.record(
        session,
        actor,
        "tree.export",
        "tree",
        tree.id,
        tree_id=tree.id,
        after={"format": "gedcom", "living": living},
    )
    await session.commit()
    return Response(
        content=text.encode("utf-8"),
        media_type="application/x-gedcom; charset=utf-8",
        headers={
            "Content-Disposition": _attachment(_file_name(tree.name), "tree.ged"),
            "Cache-Control": "no-store",
        },
    )


@router.get("/book", response_class=Response)
async def export_book(
    access: TreeViewer,
    session: SessionDep,
    actor: ActorDep,
    seen: VisibilityDep,
    storage: Annotated[Storage, Depends(get_storage)],
    edition: Annotated[Edition, Query(description="view: light, for screens; print: 300 dpi")] = (
        Edition.view
    ),
    lang: Language | None = None,
    order: Literal["birth", "name"] = "birth",
    living: Annotated[bool, Query(description="False: no pages about living people")] = True,
    all_people: Annotated[
        bool, Query(alias="all", description="False: only people with a photo or a life story")
    ] = False,
) -> Response:
    """The family album as a PDF: a cover and contents, then a spread per person (main photo
    on the left page, life story on the right) in the style of the person's era, over a faint
    view of the city where they were born / lived (D119).
    Readers who see only the basics of living people get no pages about them."""
    tree = access.tree
    language = lang or (actor.user.preferred_language if actor.user else Language.uk)
    pdf, count = await build_book(
        session,
        tree,
        seen,
        storage,
        edition=edition,
        language=language,
        order=order,
        include_living=living and not seen.restricted,
        only_with_content=not all_people,
        app_version=get_settings().app_version,
    )
    audit.record(
        session,
        actor,
        "tree.export",
        "tree",
        tree.id,
        tree_id=tree.id,
        after={"format": "book", "edition": edition.value, "people": count},
    )
    await session.commit()
    suffix = "-album-print.pdf" if edition == Edition.print else "-album.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": _attachment(_file_name(tree.name, suffix), "family-album.pdf"),
            "Cache-Control": "no-store",
        },
    )
