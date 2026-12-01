"""Family branches of the album (D119): every person belongs to the surname line they were born
into, and the largest lines get a colour of their own — on the photo frame, a bookmark ribbon
on the story page, and a dot in the contents (with a legend). The colours are softened towards
the era's ink for older pages, so a branch keeps its colour while each page keeps its period
look.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable

from .eras import RGB, Era

# Heritage colours, in the order branches get them (largest branch first).
PALETTE: tuple[RGB, ...] = (
    (128, 34, 52),  # burgundy
    (36, 96, 62),  # forest green
    (34, 56, 104),  # navy
    (172, 118, 30),  # ochre
    (98, 48, 102),  # plum
    (22, 102, 108),  # teal
    (164, 72, 38),  # rust
    (74, 84, 100),  # slate
)
MIN_PEOPLE = 3  # a smaller line has no colour of its own

# How far a branch colour moves towards the era's ink (older pages: softer, browner).
_SOFTEN = {
    "imperial": 0.45,
    "nouveau": 0.35,
    "deco": 0.2,
    "album": 0.2,
    "modern": 0.0,
    "timeless": 0.3,
}

# Feminine surname forms → the line's common form (Шевчук stays, Ковальська → Ковальський).
_FEMININE = (
    (re.compile(r"(с|ц|з)ька$"), r"\1ький"),
    (re.compile(r"(s|c|dz)ka$"), r"\1ki"),
    (re.compile(r"(ов|ев|єв|ёв)а$"), r"\1"),
    (re.compile(r"(ін|ин|ын)а$"), r"\1"),
    (re.compile(r"(ow|ew)a$"), r"\1"),
)


def branch_name(surname: str | None) -> str | None:
    """The line a birth surname belongs to, as shown in the legend; None without a surname."""
    if not surname or not surname.strip() or surname.strip() == "?":
        return None
    name = surname.strip()
    if len(name) > 4:
        for pattern, repl in _FEMININE:
            if pattern.search(name):
                return pattern.sub(repl, name)
    return name


def assign(branches: Iterable[str | None]) -> dict[str, RGB]:
    """Colours for the largest lines (at least MIN_PEOPLE people), largest first."""
    counts = Counter(b for b in branches if b)
    ranked = sorted(
        (b for b, n in counts.items() if n >= MIN_PEOPLE), key=lambda b: (-counts[b], b)
    )
    return dict(zip(ranked, PALETTE, strict=False))


def for_era(color: RGB, era: Era) -> RGB:
    k = _SOFTEN.get(era.key, 0.3)
    r, g, b = (round(c * (1 - k) + i * k) for c, i in zip(color, era.ink, strict=True))
    return (r, g, b)
