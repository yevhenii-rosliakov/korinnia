"""The printable family book (PDF): one spread per person — main photo on the left page, life
story on the right — styled after the person's era, in a screen or a print edition (D119)."""

from __future__ import annotations

from datetime import date

import anyio
import anyio.from_thread
import anyio.to_thread
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import Language
from app.core.errors import AppError
from app.models import Tree
from app.services.visibility import Visibility
from app.storage import Storage
from app.storage.base import StorageError

from .data import BookPerson, load_book
from .images import Edition, PreparedImage, prepare
from .render import BookMeta, render_book

# Photos per book: every photo is kept in the PDF being built, in memory.
MAX_PHOTOS = {Edition.view: 600, Edition.print: 250}
# People per book (pages without photos are cheap, but the request must end in time).
MAX_PEOPLE = 2000

__all__ = ["MAX_PHOTOS", "BookPerson", "Edition", "build_book"]


async def build_book(
    session: AsyncSession,
    tree: Tree,
    seen: Visibility,
    storage: Storage,
    *,
    edition: Edition,
    language: Language,
    order: str,
    include_living: bool,
    only_with_content: bool,
    app_version: str,
) -> tuple[bytes, int]:
    """The PDF and the number of people in it."""
    today = date.today()
    people = await load_book(
        session,
        tree,
        seen,
        include_living=include_living,
        only_with_content=only_with_content,
        order=order,
        today=today,
    )
    if not people:
        raise AppError("book_empty", status_code=422)
    photos = sum(1 for p in people if p.photo)
    if photos > MAX_PHOTOS[edition] or len(people) > MAX_PEOPLE:
        raise AppError(
            "book_too_large",
            status_code=422,
            extra={"people": len(people), "photos": photos, "max_photos": MAX_PHOTOS[edition]},
        )
    meta = BookMeta(tree.name, language, edition, today, app_version)

    def image_for(person: BookPerson) -> PreparedImage | None:
        """Runs in the worker thread: read the file through the event loop, resize here."""
        if person.photo is None:
            return None
        keys = [person.photo.web_key, person.photo.original_key]
        if edition == Edition.print:
            keys.reverse()
        for key in filter(None, keys):
            try:
                raw = anyio.from_thread.run(storage.read_bytes, key)
            except StorageError:
                continue
            image = prepare(raw, edition)
            if image is not None:
                return image
        return None

    pdf = await anyio.to_thread.run_sync(render_book, meta, people, image_for)
    return pdf, len(people)
