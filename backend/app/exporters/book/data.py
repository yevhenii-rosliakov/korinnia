"""What the family book shows, loaded in a fixed number of queries into plain data, so the
PDF can be rendered in a worker thread without the database."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dates import PartialDate
from app.core.enums import MediaKind, NameType, ProcessingStatus
from app.models import MediaFile, ParentChild, Partnership, Person, PersonName, Tree
from app.services.genealogy.common import name_display, pick_primary
from app.services.genealogy.vitals import load_vitals
from app.services.visibility import Visibility

from .eras import era_for, reference_year
from .text import life_years


@dataclass(slots=True)
class BookPhoto:
    media_id: uuid.UUID
    original_key: str
    web_key: str | None
    title: str | None
    date: PartialDate | None


@dataclass(slots=True)
class BookPerson:
    id: uuid.UUID
    name: str
    sort_name: str
    is_living: bool
    era: str
    birth: PartialDate | None = None
    birth_place: str | None = None
    death: PartialDate | None = None
    death_place: str | None = None
    other_names: list[str] = field(default_factory=list)
    occupation: str | None = None
    education: str | None = None
    summary: str | None = None
    biography: str | None = None
    parents: list[str] = field(default_factory=list)
    partners: list[tuple[str, PartialDate | None]] = field(default_factory=list)
    children: list[str] = field(default_factory=list)
    photo: BookPhoto | None = None

    @property
    def years(self) -> str:
        return life_years(self.birth, self.death, self.is_living)


def _date(d: PartialDate | None) -> PartialDate | None:
    return None if d is None or d.is_empty else d


async def load_book(
    session: AsyncSession,
    tree: Tree,
    seen: Visibility,
    *,
    include_living: bool,
    only_with_content: bool,
    order: str,
    today: date,
) -> list[BookPerson]:
    """People of the book in reading order. Readers who see only the basics of living people
    (D114) never get pages about them; their names still appear in family lists."""
    persons = list(
        await session.scalars(
            select(Person).where(Person.tree_id == tree.id, Person.deleted_at.is_(None))
        )
    )
    alive = {p.id for p in persons}
    names: dict[uuid.UUID, list[PersonName]] = defaultdict(list)
    if alive:
        for n in await session.scalars(select(PersonName).where(PersonName.person_id.in_(alive))):
            names[n.person_id].append(n)
    vitals = await load_vitals(session, tree.id)

    def label(pid: uuid.UUID) -> str:
        v = vitals.get(pid)
        person = by_id[pid]
        years = life_years(
            v.birth_date if v else None, None if seen.hides_person(pid) else (
                v.death_date if v else None
            ), person.is_living,
        )  # fmt: skip
        name = name_display(pick_primary(names[pid]))
        return f"{name} ({years})" if years else name

    by_id = {p.id: p for p in persons}
    parents: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    children: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for link in await session.scalars(
        select(ParentChild).where(ParentChild.tree_id == tree.id, ParentChild.deleted_at.is_(None))
    ):
        if link.parent_id in alive and link.child_id in alive:
            parents[link.child_id].append(link.parent_id)
            children[link.parent_id].append(link.child_id)
    partners: dict[uuid.UUID, list[tuple[uuid.UUID, PartialDate | None]]] = defaultdict(list)
    for p in await session.scalars(
        select(Partnership)
        .where(Partnership.tree_id == tree.id, Partnership.deleted_at.is_(None))
        .order_by(Partnership.start_sort.asc().nulls_last())
    ):
        if p.person_a_id in alive and p.person_b_id in alive:
            hidden = seen.hides_person(p.person_a_id) or seen.hides_person(p.person_b_id)
            start = None if hidden else _date(p.start_date)
            partners[p.person_a_id].append((p.person_b_id, start))
            partners[p.person_b_id].append((p.person_a_id, start))

    photo_ids = {p.primary_photo_id for p in persons if p.primary_photo_id}
    photos: dict[uuid.UUID, MediaFile] = {}
    if photo_ids:
        photos = {
            m.id: m
            for m in await session.scalars(
                select(MediaFile).where(
                    MediaFile.id.in_(photo_ids),
                    MediaFile.deleted_at.is_(None),
                    MediaFile.kind == MediaKind.photo,
                    or_(
                        MediaFile.processing_status == ProcessingStatus.ready,
                        MediaFile.web_key.is_not(None),
                    ),
                )
            )
        }

    def by_birth(pid: uuid.UUID) -> date:
        v = vitals.get(pid)
        sort = v.birth_date.sort_key() if v and v.birth_date else None
        return sort or date.max

    book: list[BookPerson] = []
    for person in persons:
        if seen.hides_person(person.id) or (person.is_living and not include_living):
            continue
        own = sorted(names[person.id], key=lambda n: (not n.is_primary, n.sort_order))
        primary = pick_primary(own)
        v = vitals.get(person.id)
        birth = _date(v.birth_date) if v else None
        death = _date(v.death_date) if v else None
        media = photos.get(person.primary_photo_id) if person.primary_photo_id else None
        photo = None
        if media is not None and not seen.hides_media(media.id):
            photo = BookPhoto(
                media.id, media.original_key, media.web_key, media.title, _date(media.date)
            )
        biography = (person.biography or "").strip() or None
        if only_with_content and photo is None and biography is None:
            continue
        ref = reference_year(
            birth.year if birth else None,
            death.year if death else None,
            living=person.is_living,
            today=today.year,
        )
        others = []
        for n in own:
            if n is primary or (n.type == NameType.birth and not n.last_name):
                continue
            text = name_display(n)
            if text != "?" and text != name_display(primary) and text not in others:
                others.append(text)
        book.append(
            BookPerson(
                id=person.id,
                name=name_display(primary),
                sort_name=" ".join(
                    filter(None, [primary.last_name, primary.first_name] if primary else [])
                ).casefold(),
                is_living=person.is_living,
                era=era_for(ref).key,
                birth=birth,
                birth_place=v.birth.place.name if v and v.birth and v.birth.place else None,
                death=death,
                death_place=v.death.place.name if v and v.death and v.death.place else None,
                other_names=others,
                occupation=(person.occupation or "").strip() or None,
                education=(person.education or "").strip() or None,
                summary=(person.short_summary or "").strip() or None,
                biography=biography,
                parents=[label(pid) for pid in sorted(parents[person.id], key=by_birth)],
                partners=[(label(pid), start) for pid, start in partners[person.id]],
                children=[label(pid) for pid in sorted(children[person.id], key=by_birth)],
                photo=photo,
            )
        )
    if order == "name":
        book.sort(key=lambda b: (b.sort_name or b.name.casefold(), by_birth(b.id)))
    else:
        book.sort(key=lambda b: (by_birth(b.id), b.sort_name or b.name.casefold()))
    return book
