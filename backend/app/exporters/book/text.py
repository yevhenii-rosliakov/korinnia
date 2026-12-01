"""Words of the family album (PDF) in uk / en / pl, localised partial dates, and the small subset of
Markdown (biographies are Markdown) that the book renders."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.dates import PartialDate
from app.core.enums import DatePrecision, Language

LABELS: dict[Language, dict[str, str]] = {
    Language.uk: {
        "book": "Родинний альбом",
        "contents": "Зміст",
        "born": "Народження",
        "died": "Смерть",
        "occupation": "Заняття",
        "education": "Освіта",
        "other_names": "Інші імена",
        "parents": "Батьки",
        "partners": "Подружжя",
        "children": "Діти",
        "biography": "Біографія",
        "no_biography": "Історію життя ще не записано.",
        "married": "шлюб {date}",
        "made_with": "Створено в Korinnia {date}",
        "print_edition": "Видання для друку",
        "view_edition": "Видання для перегляду",
        "people": "Людей в альбомі: {n}",
        "background": "Тло: {landmark}, {city}",
        "credits": "Види міст",
        "branches": "Гілки родини",
        "credits_note": (
            "Старі світлини й листівки на тлі сторінок — суспільне надбання, з Wikimedia Commons."
        ),
        "approx": "бл. {date}",
        "before": "до {date}",
        "after": "після {date}",
        "between": "між {from_} і {to}",
    },
    Language.en: {
        "book": "Family album",
        "contents": "Contents",
        "born": "Born",
        "died": "Died",
        "occupation": "Occupation",
        "education": "Education",
        "other_names": "Other names",
        "parents": "Parents",
        "partners": "Spouses and partners",
        "children": "Children",
        "biography": "Life story",
        "no_biography": "No life story has been written yet.",
        "married": "married {date}",
        "made_with": "Made with Korinnia on {date}",
        "print_edition": "Print edition",
        "view_edition": "Screen edition",
        "people": "People in this album: {n}",
        "background": "Background: {landmark}, {city}",
        "credits": "City views",
        "branches": "Family branches",
        "credits_note": (
            "The old photographs and postcards behind the pages are in the public domain, "
            "from Wikimedia Commons."
        ),
        "approx": "about {date}",
        "before": "before {date}",
        "after": "after {date}",
        "between": "between {from_} and {to}",
    },
    Language.pl: {
        "book": "Album rodzinny",
        "contents": "Spis treści",
        "born": "Urodzenie",
        "died": "Śmierć",
        "occupation": "Zajęcie",
        "education": "Wykształcenie",
        "other_names": "Inne imiona i nazwiska",
        "parents": "Rodzice",
        "partners": "Małżonkowie i partnerzy",
        "children": "Dzieci",
        "biography": "Historia życia",
        "no_biography": "Historia życia nie została jeszcze spisana.",
        "married": "ślub {date}",
        "made_with": "Utworzono w Korinnia {date}",
        "print_edition": "Wydanie do druku",
        "view_edition": "Wydanie do przeglądania",
        "people": "Osób w albumie: {n}",
        "background": "W tle: {landmark}, {city}",
        "credits": "Widoki miast",
        "branches": "Gałęzie rodu",
        "credits_note": (
            "Dawne fotografie i pocztówki w tle stron są w domenie publicznej, z Wikimedia Commons."
        ),
        "approx": "ok. {date}",
        "before": "przed {date}",
        "after": "po {date}",
        "between": "między {from_} a {to}",
    },
}

# Day + month (genitive where the language needs it), and month + year (nominative).
_MONTHS_DAY = {
    Language.uk: "січня лютого березня квітня травня червня липня серпня вересня жовтня "
    "листопада грудня",
    Language.en: "January February March April May June July August September October "
    "November December",
    Language.pl: "stycznia lutego marca kwietnia maja czerwca lipca sierpnia września "
    "października listopada grudnia",
}
_MONTHS_ALONE = {
    Language.uk: "січень лютий березень квітень травень червень липень серпень вересень "
    "жовтень листопад грудень",
    Language.en: _MONTHS_DAY[Language.en],
    Language.pl: "styczeń luty marzec kwiecień maj czerwiec lipiec sierpień wrzesień "
    "październik listopad grudzień",
}


def _point(lang: Language, y: int, m: int | None, d: int | None) -> str:
    if m and d:
        month = _MONTHS_DAY[lang].split()[m - 1]
        return f"{month} {d}, {y}" if lang == Language.en else f"{d} {month} {y}"
    if m:
        return f"{_MONTHS_ALONE[lang].split()[m - 1]} {y}"
    return str(y)


def format_date(d: PartialDate | None, lang: Language) -> str:
    """Like the app's `formatPartialDate`: "14 лютого 1931", "about 1850", "między 1914 a 1918"."""
    if d is None or d.is_empty:
        return ""
    if d.year is None:
        return d.phrase or ""
    point = _point(lang, d.year, d.month, d.day)
    words = LABELS[lang]
    match d.precision:
        case DatePrecision.approx:
            return words["approx"].format(date=point)
        case DatePrecision.before:
            return words["before"].format(date=point)
        case DatePrecision.after:
            return words["after"].format(date=point)
        case DatePrecision.between:
            end = _point(lang, d.end_year or d.year, d.end_month, d.end_day)
            return words["between"].format(from_=point, to=end)
        case _:
            return point


_DECADE = re.compile(r"\b(\d{3}0)s\b")
_YEAR_WORDS = {
    Language.uk: {"c. ": "бл. ", "before ": "до ", "after ": "після "},
    Language.en: {},
    Language.pl: {"c. ": "ok. ", "before ": "przed ", "after ": "po "},
}
_DECADES = {Language.uk: r"\1-ті", Language.en: r"\1s", Language.pl: r"lata \1."}


def localize_year(text: str, lang: Language) -> str:
    """A city view's year as written in the credits ("c. 1900", "before 1917", "1890s") in
    the album's language: "бл. 1900", "przed 1917", "1890-ті"."""
    for en, word in _YEAR_WORDS[lang].items():
        if text.startswith(en):
            text = word + text[len(en) :]
    return _DECADE.sub(_DECADES[lang], text)


def short_year(d: PartialDate | None) -> str:
    """Compact year for lists: "1890", "~1850", "1914–1918" (as on the tree cards)."""
    if d is None or d.year is None:
        return ""
    match d.precision:
        case DatePrecision.approx:
            return f"~{d.year}"
        case DatePrecision.before:
            return f"<{d.year}"
        case DatePrecision.after:
            return f">{d.year}"
        case DatePrecision.between:
            return f"{d.year}–{d.end_year or ''}"
        case _:
            return str(d.year)


def life_years(birth: PartialDate | None, death: PartialDate | None, living: bool) -> str:
    b, d = short_year(birth), short_year(death)
    if living and not d:
        return b
    if not b and not d:
        return ""
    return f"{b or '?'} – {d or '?'}"


# --- Markdown -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Block:
    kind: str  # "p" paragraph, "h" heading, "li" list item, "quote"
    text: str  # inline text in fpdf2's markdown (**bold**, __italic__)


_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_ITALIC_STAR = re.compile(r"(?<![*\w])\*(?!\*)(\S(?:.*?\S)?)\*(?![*\w])")
_ITALIC_UNDERSCORE = re.compile(r"(?<![_\w])_(?!_)(\S(?:.*?\S)?)_(?![_\w])")
_LIST = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_HEADING = re.compile(r"^#{1,6}\s+")


def inline(text: str) -> str:
    """Markdown inline text → fpdf2's markdown: links become their text, *x* / _x_ become
    __x__ (italic), **x** stays bold; a literal "--" or "__" is escaped (fpdf2 would read
    them as underline / italic markers)."""
    text = _IMAGE.sub("", text)
    text = _LINK.sub(r"\1", text)
    text = text.replace("\\", "\\\\").replace("--", "\\--").replace("__", "\\__")
    text = _ITALIC_STAR.sub(r"__\1__", text)
    text = _ITALIC_UNDERSCORE.sub(r"__\1__", text)
    return text.strip()


def markdown_blocks(source: str | None) -> list[Block]:
    """Paragraphs, headings, list items and quotes; other syntax is shown as text."""
    if not source:
        return []
    blocks: list[Block] = []
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            blocks.append(Block("p", inline(" ".join(paragraph))))
            paragraph.clear()

    for raw in source.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line or (set(line) <= {"-", "*", "_"} and len(line) >= 3):
            flush()
        elif _HEADING.match(line):
            flush()
            blocks.append(Block("h", inline(_HEADING.sub("", line).replace("**", ""))))
        elif _LIST.match(raw):
            flush()
            blocks.append(Block("li", inline(_LIST.sub("", raw))))
        elif line.startswith(">"):
            flush()
            blocks.append(Block("quote", inline(line.lstrip("> "))))
        elif blocks and blocks[-1].kind == "li" and raw.startswith((" ", "\t")) and not paragraph:
            # A wrapped list item continues on the next line.
            last = blocks.pop()
            blocks.append(Block("li", f"{last.text} {inline(line)}"))
        else:
            paragraph.append(line)
    flush()
    return [b for b in blocks if b.text]
