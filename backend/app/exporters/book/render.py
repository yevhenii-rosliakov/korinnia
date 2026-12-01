"""The family album as a PDF (fpdf2): a cover, contents, then one spread per person — the main
photo on the left (even) page, the life story on the right (odd) page — each spread dressed in
the style of the person's era (eras.py), over an almost transparent view of the city where they
were born (left page) and lived (right page) when there is one (cities/), else the era's
pattern; a credits page for the city views closes the album.

Page order follows a printed book: page 1 is a right-hand page, so every left page is even. A
life story longer than its page continues overleaf and the next spread is padded back to a
left page.
"""

from __future__ import annotations

import io
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import Align, PageLayout, XPos, YPos
from fpdf.outline import OutlineSection

from app.core.dates import PartialDate
from app.core.enums import DatePrecision, Language

from . import branches, cities
from .data import BookPerson
from .eras import BY_KEY, FRAME_LINE, NO_FRAME, PATTERN_OPACITY, RGB, TIMELESS, Era
from .images import Edition, PreparedImage, city_background
from .text import LABELS, Block, format_date, inline, localize_year, markdown_blocks

FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
_FONTS = {
    "serif": ("DejaVuSerif", "Italic"),
    "sans": ("DejaVuSans", "Oblique"),
    "sans-condensed": ("DejaVuSansCondensed", "Oblique"),
}

PAGE_W, PAGE_H = 210.0, 297.0
TOP, BOTTOM, OUTER = 28.0, 28.0, 22.0
# The print edition leaves a wider inner margin for the binding.
INNER = {Edition.view: 22.0, Edition.print: 28.0}
ORNAMENT_INSET = {Edition.view: 10.0, Edition.print: 13.0}
TOC_LINES_PER_PAGE = 34
BIO_SIZES = (11.0, 10.0, 9.2)


@dataclass(frozen=True, slots=True)
class BookMeta:
    title: str
    language: Language
    edition: Edition
    generated: date
    app_version: str


class _Book(FPDF):
    def __init__(self, meta: BookMeta) -> None:
        super().__init__(orientation="P", unit="mm", format="A4")
        self.meta = meta
        self.words = LABELS[meta.language]
        self.era: Era = TIMELESS
        self.first_numbered = 10**9  # set once the front matter is done
        self.patterned = False  # era patterns only behind the people's spreads
        self.page_city: str | None = None  # city view for pages added next
        self.drawn_city: cities.City | None = None  # city view of the current page
        self.cities_used: dict[str, cities.City] = {}
        self._backgrounds: dict[tuple[str, str], bytes] = {}
        self.branch_colors: dict[str, RGB] = {}  # branch → colour (branches.assign)
        self.toc_colors: list[RGB | None] = []  # per contents entry, in page order
        self.set_auto_page_break(True, margin=BOTTOM)
        self.set_margins(OUTER, TOP, OUTER)
        for family, (stem, oblique) in _FONTS.items():
            self.add_font(family, "", FONT_DIR / f"{stem}.ttf")
            self.add_font(family, "B", FONT_DIR / f"{stem}-Bold.ttf")
            self.add_font(family, "I", FONT_DIR / f"{stem}-{oblique}.ttf")
            self.add_font(family, "BI", FONT_DIR / f"{stem}-Bold{oblique}.ttf")
        self.set_title(f"{meta.title} — {self.words['book']}")
        self.set_creator(f"Korinnia {meta.app_version}")
        self.set_lang(meta.language.value)
        # Viewers open the book as spreads, the cover alone on the right.
        self.page_layout = PageLayout.TWO_PAGE_RIGHT
        if meta.edition == Edition.view:
            self.set_compression(True)

    # --- Every page -------------------------------------------------------------------------

    @property
    def is_left(self) -> bool:
        return self.page_no() % 2 == 0

    def header(self) -> None:
        inner = INNER[self.meta.edition]
        left, right = (OUTER, inner) if self.is_left else (inner, OUTER)
        self.set_left_margin(left)
        self.set_right_margin(right)
        e = self.era
        city = cities.by_key(self.page_city) if self.page_city else None
        self.drawn_city = city
        if city is not None:
            key = (city.key, e.key)
            if key not in self._backgrounds:
                self._backgrounds[key] = city_background(
                    city.image, e.paper, e.ink, self.meta.edition
                )
            # The same bytes are embedded once however many pages use them.
            self.image(io.BytesIO(self._backgrounds[key]), x=0, y=0, w=PAGE_W, h=PAGE_H)
            self.cities_used.setdefault(city.key, city)
        else:
            with self.local_context(fill_color=e.paper):
                self.rect(0, 0, PAGE_W, PAGE_H, style="F")
        if city is None and e.pattern is not None and self.patterned:
            with self.local_context(
                draw_color=e.accent,
                fill_color=e.accent,
                fill_opacity=PATTERN_OPACITY,
                stroke_opacity=PATTERN_OPACITY,
            ):
                e.pattern(self, PAGE_W, PAGE_H)
        with self.local_context(draw_color=e.accent, fill_color=e.accent):
            e.ornament(self, PAGE_W, PAGE_H, ORNAMENT_INSET[self.meta.edition])
        self.set_xy(left, TOP)

    def footer(self) -> None:
        if self.page_no() < self.first_numbered:
            return
        y = PAGE_H - ORNAMENT_INSET[self.meta.edition] - 9
        number = str(self.page_no())
        self.use_font(self.era.body_font, "", 9, self.era.muted)
        width = self.get_string_width(number)
        x = self.l_margin if self.is_left else PAGE_W - self.r_margin - width
        self.band(x, y, width, 5)
        self.set_y(y)
        self.cell(0, 5, number, align=Align.L if self.is_left else Align.R)
        if self.drawn_city is not None:
            caption = self.city_caption(self.drawn_city)
            self.use_font(self.era.body_font, "I", 7, self.era.muted)
            width = min(self.get_string_width(caption), self.epw - 24)
            self.band(self.l_margin + (self.epw - width) / 2, y + 0.4, width, 4.5)
            self.set_xy(self.l_margin + 12, y + 0.4)
            self.cell(self.epw - 24, 4.5, caption, align=Align.C)

    BAND_OPACITY = 0.8

    def band(self, x: float, y: float, w: float, h: float) -> None:
        """A soft band of paper behind small text, so it stays readable over a city view
        (nothing on pages without one)."""
        if self.drawn_city is None:
            return
        pad = 1.6
        with self.local_context(fill_color=self.era.paper, fill_opacity=self.BAND_OPACITY):
            self.rect(
                x - pad, y - 0.3, w + 2 * pad, h + 0.6,
                style="F", round_corners=True, corner_radius=1.2,
            )  # fmt: skip

    def city_caption(self, city: cities.City) -> str:
        lang = self.meta.language.value
        text = self.words["background"].format(
            landmark=city.landmark.get(lang) or city.landmark["en"], city=city.names[lang]
        )
        return f"{text}, {localize_year(city.year, self.meta.language)}" if city.year else text

    def use_font(self, family: str, style: str, size: float, color: tuple[int, int, int]) -> None:
        self.set_font(family, style, size)
        self.set_text_color(*color)

    def text_block(self, h: float, text: str, *, align: str = "L", markdown: bool = False) -> None:
        self.multi_cell(
            0, h, text, align=align, markdown=markdown, new_x=XPos.LMARGIN, new_y=YPos.NEXT
        )

    # --- Cover and front matter ---------------------------------------------------------

    def cover(self, people: Sequence[BookPerson]) -> None:
        self.era = BY_KEY["imperial"]
        self.add_page()
        e = self.era
        self.set_y(PAGE_H * 0.33)
        self.use_font(e.heading_font, "B", 30, e.ink)
        self.text_block(13, self.meta.title, align="C")
        self.ln(4)
        with self.local_context(draw_color=e.accent, fill_color=e.accent):
            self.divider(PAGE_W / 2, self.get_y() + 3, 46)
        self.ln(10)
        self.use_font(e.heading_font, "I", 16, e.accent)
        self.text_block(8, self.words["book"], align="C")
        years = [p.birth.year for p in people if p.birth and p.birth.year]
        if years:
            self.ln(3)
            self.use_font(e.body_font, "", 12, e.muted)
            self.text_block(6, f"{min(years)} – {self.meta.generated.year}", align="C")

    def divider(self, cx: float, y: float, width: float) -> None:
        self.set_line_width(0.4)
        self.line(cx - width / 2, y, cx - 3, y)
        self.line(cx + 3, y, cx + width / 2, y)
        self.polygon([(cx, y - 1.8), (cx + 1.8, y), (cx, y + 1.8), (cx - 1.8, y)], style="F")

    def colophon(self, count: int) -> None:
        """The page right after the contents: what this book is."""
        e = self.era
        self.set_y(PAGE_H * 0.42)
        self.use_font(e.heading_font, "B", 15, e.ink)
        self.text_block(8, self.meta.title, align="C")
        self.ln(2)
        self.use_font(e.body_font, "", 10.5, e.muted)
        printed = self.meta.edition == Edition.print
        made = format_day(self.meta.generated, self.meta.language)
        lines = [
            self.words["people"].format(n=count),
            self.words["print_edition" if printed else "view_edition"],
            self.words["made_with"].format(date=made),
        ]
        for line in lines:
            self.text_block(6, line, align="C")

    def contents(self, count: int) -> None:
        """Reserve the contents pages (filled in at the end, when page numbers are known) so
        that the page after them is a right-hand page: spreads then start on the left."""
        pages = max(1, math.ceil((count + self.legend_lines()) / TOC_LINES_PER_PAGE))
        if pages % 2 == 0:
            self.add_page()  # inside of the cover stays empty; contents start on page 3
        self.add_page()
        self.insert_toc_placeholder(self._render_contents, pages=pages)
        # fpdf2 has already broken to the next page: a right-hand page for the colophon.

    LEGEND_PER_ROW = 4

    def legend_lines(self) -> int:
        """Contents lines taken by the branch legend: title, rows of colours, a gap."""
        if not self.branch_colors:
            return 0
        return 2 + math.ceil(len(self.branch_colors) / self.LEGEND_PER_ROW)

    def legend(self) -> None:
        e = TIMELESS
        self.use_font(e.body_font, "B", 8, e.muted)
        self.cell(0, 6.4, self.words["branches"].upper(), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        col = self.epw / self.LEGEND_PER_ROW
        items = list(self.branch_colors.items())
        for row in range(0, len(items), self.LEGEND_PER_ROW):
            y = self.get_y()
            for i, (name, color) in enumerate(items[row : row + self.LEGEND_PER_ROW]):
                x = self.l_margin + i * col
                with self.local_context(fill_color=color):
                    self.circle(x=x + 1.6, y=y + 3.2, radius=1.6, style="F")
                self.use_font(e.body_font, "", 10, e.ink)
                self.set_xy(x + 5, y)
                self.cell(col - 6, 6.4, name)
            self.set_xy(self.l_margin, y + 6.4)
        self.ln(6.4)

    def _render_contents(self, pdf: FPDF, outline: list[OutlineSection]) -> None:
        e = TIMELESS
        legend = self.legend_lines()
        # The first page holds fewer entries when the legend is on it.
        chunks = [(0, TOC_LINES_PER_PAGE - legend)]
        while chunks[-1][1] < len(outline):
            end = chunks[-1][1]
            chunks.append((end, end + TOC_LINES_PER_PAGE))
        for start, stop in chunks:
            if start:
                self.add_page()
            inner = INNER[self.meta.edition]
            left = OUTER if self.is_left else inner
            right = inner if self.is_left else OUTER
            self.set_left_margin(left)
            self.set_right_margin(right)
            self.set_xy(left, TOP)
            if not start:
                self.use_font(e.heading_font, "B", 20, e.ink)
                self.text_block(10, self.words["contents"])
                self.ln(5)
                if legend:
                    self.legend()
            for index, section in enumerate(outline[start:stop], start):
                y = self.get_y()
                color = self.toc_colors[index] if index < len(self.toc_colors) else None
                if color is not None:
                    with self.local_context(fill_color=color):
                        self.circle(x=self.l_margin + 1.4, y=y + 3.2, radius=1.3, style="F")
                self.use_font(e.body_font, "", 10.5, e.ink)
                width = self.epw - 14 - 5
                name = section.name
                while self.get_string_width(name) > width - 4 and len(name) > 4:
                    name = name[:-2].rstrip() + "…"
                self.set_x(self.l_margin + 5)
                self.cell(width, 6.4, name)
                self.use_font(e.body_font, "", 10.5, e.muted)
                self.set_xy(self.l_margin + 5 + width, y)
                self.cell(14, 6.4, str(section.page_number), align=Align.R)
                self.set_xy(self.l_margin, y + 6.4)

    # --- One person ---------------------------------------------------------------------

    def spread(self, person: BookPerson, image: PreparedImage | None) -> None:
        self.era = BY_KEY.get(person.era, TIMELESS)
        if self.is_left:
            self.page_city = None
            self.add_page()  # pad: the photo goes on a left-hand page
        self.page_city = person.birth_city or person.home_city
        self.add_page()
        label = f"{person.name} ({person.years})" if person.years else person.name
        self.start_section(label)
        self.toc_colors.append(self.branch_colors.get(person.branch or ""))
        if image is not None:
            self.photo_page(person, image)
        else:
            self.monogram_page(person)
        self.page_city = person.home_city or person.birth_city
        self.add_page()
        self.story_page(person)
        self.page_city = None

    def credits(self) -> None:
        """Where the city views come from (all public domain, from Wikimedia Commons)."""
        if not self.cities_used:
            return
        self.era = TIMELESS
        self.page_city = None
        self.add_page()
        e = self.era
        self.use_font(e.heading_font, "B", 18, e.ink)
        self.text_block(9, self.words["credits"])
        self.ln(2)
        self.use_font(e.body_font, "I", 9.5, e.muted)
        self.text_block(5, self.words["credits_note"])
        self.ln(4)
        lang = self.meta.language.value
        for city in sorted(self.cities_used.values(), key=lambda c: c.names[lang]):
            self.use_font(e.body_font, "B", 9.5, e.ink)
            self.text_block(5, self.city_caption(city).split(": ", 1)[-1])
            self.use_font(e.body_font, "", 8.5, e.muted)
            self.text_block(4.4, f"{city.artist} · {city.license} · {city.source}")
            self.ln(2)

    def branch_color(self, person: BookPerson) -> RGB | None:
        """The person's branch colour, softened for the page's era; None: no colour."""
        base = self.branch_colors.get(person.branch or "")
        return branches.for_era(base, self.era) if base else None

    def photo_page(self, person: BookPerson, image: PreparedImage) -> None:
        e = self.era
        caption = " · ".join(
            filter(
                None,
                [
                    person.photo.title if person.photo else None,
                    format_date(person.photo.date, self.meta.language) if person.photo else None,
                ],
            )
        )
        box_w = self.epw - 12
        box_h = PAGE_H - TOP - BOTTOM - (22 if caption else 10)
        scale = min(box_w / image.width, box_h / image.height)
        w, h = image.width * scale, image.height * scale
        x = self.l_margin + (self.epw - w) / 2
        y = TOP + 4 + (box_h - h) / 2
        branch = self.branch_color(person)
        color = branch or e.frame_color or e.accent
        frame = FRAME_LINE if branch and e.frame is NO_FRAME else e.frame
        with self.local_context(draw_color=color, fill_color=color):
            frame(self, x, y, w, h, False)
        self.image(io.BytesIO(image.data), x=x, y=y, w=w, h=h)
        with self.local_context(draw_color=color, fill_color=color):
            frame(self, x, y, w, h, True)
        if caption:
            self.set_y(y + h + 10)
            self.use_font(e.body_font, "I", 9.5, e.muted)
            lines = self.multi_cell(0, 5, caption, align="C", dry_run=True, output="LINES")
            assert isinstance(lines, list)
            width = max((self.get_string_width(line) for line in lines), default=0)
            self.band(self.l_margin + (self.epw - width) / 2, self.get_y(), width, 5 * len(lines))
            self.text_block(5, caption, align="C")

    def monogram_page(self, person: BookPerson) -> None:
        """No photo: the person's initials in a cameo."""
        e = self.era
        cx, cy, rw, rh = PAGE_W / 2, PAGE_H * 0.42, 74.0, 94.0
        color = self.branch_color(person) or e.accent
        with self.local_context(draw_color=color, fill_color=color):
            self.set_line_width(0.8)
            self.ellipse(cx - rw / 2, cy - rh / 2, rw, rh)
            self.set_line_width(0.25)
            self.ellipse(cx - rw / 2 + 3, cy - rh / 2 + 3, rw - 6, rh - 6)
        initials = "".join(w[0] for w in person.name.replace("(", "").split()[:2] if w).upper()
        self.use_font(e.heading_font, "", 44, color)
        self.set_xy(self.l_margin, cy - 10)
        self.text_block(20, initials or "?", align="C")
        self.set_y(cy + rh / 2 + 10)
        self.use_font(e.heading_font, "B", 16, e.ink)
        self.text_block(8, person.name, align="C")
        if person.years:
            self.use_font(e.body_font, "", 11, e.muted)
            self.text_block(6, person.years, align="C")

    def ribbon(self, color: RGB) -> None:
        """A bookmark ribbon in the branch colour, hanging from the top of the page's outer
        edge, ending above the name."""
        w, length = 7.0, TOP - 5
        x = PAGE_W - OUTER - 6 - w if not self.is_left else OUTER + 6
        with self.local_context(fill_color=color):
            self.polygon(
                [(x, 0), (x + w, 0), (x + w, length), (x + w / 2, length - 3.2), (x, length)],
                style="F",
            )

    def story_page(self, person: BookPerson) -> None:
        e = self.era
        lang = self.meta.language
        branch = self.branch_color(person)
        if branch is not None:
            self.ribbon(branch)
            self.set_xy(self.l_margin, TOP)
        self.use_font(e.heading_font, "B", 22, e.ink)
        self.text_block(10, person.name)
        if person.years:
            self.use_font(e.body_font, "", 13, e.muted)
            self.text_block(7, person.years)
        self.ln(3)
        with self.local_context(draw_color=branch or e.accent):
            self.set_line_width(0.7)
            self.line(self.l_margin, self.get_y(), self.l_margin + 30, self.get_y())
        self.ln(5)

        facts: list[tuple[str, str]] = []
        if person.other_names:
            facts.append((self.words["other_names"], ", ".join(person.other_names)))
        for key, d, place in (
            ("born", person.birth, person.birth_place),
            ("died", person.death, person.death_place),
        ):
            text = ", ".join(filter(None, [format_date(d, lang), place]))
            if text:
                facts.append((self.words[key], text))
        if person.occupation:
            facts.append((self.words["occupation"], person.occupation))
        if person.education:
            facts.append((self.words["education"], person.education))
        if person.parents:
            facts.append((self.words["parents"], "\n".join(person.parents)))
        if person.partners:
            lines = []
            for name, start in person.partners:
                when = format_date(start, lang)
                lines.append(f"{name}, {self.words['married'].format(date=when)}" if when else name)
            facts.append((self.words["partners"], "\n".join(lines)))
        if person.children:
            facts.append((self.words["children"], "\n".join(person.children)))
        for label, value in facts:
            self.fact(label, value)
        self.ln(4)

        blocks = markdown_blocks(person.biography)
        if person.summary:
            blocks.insert(0, Block("quote", inline(person.summary)))
        if not blocks:
            self.use_font(e.body_font, "I", 10.5, e.muted)
            self.text_block(6, self.words["no_biography"])
            return
        # The largest type at which the story still fits its page (long ones continue overleaf).
        room = PAGE_H - BOTTOM - self.get_y()
        size = next((s for s in BIO_SIZES if self.story_height(blocks, s) <= room), BIO_SIZES[-1])
        self.story(blocks, size)

    def fact(self, label: str, value: str) -> None:
        e = self.era
        y = self.get_y()
        label_w = 36.0
        if y + 6 > PAGE_H - BOTTOM:
            self.add_page()
            y = self.get_y()
        self.use_font(e.body_font, "B", 7.5, e.muted)
        self.set_xy(self.l_margin, y + 0.9)
        self.multi_cell(label_w - 2, 3.6, label.upper(), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        below_label = self.get_y()
        self.use_font(e.body_font, "", 10, e.ink)
        self.set_xy(self.l_margin + label_w, y)
        self.multi_cell(self.epw - label_w, 5.2, value, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_y(max(self.get_y(), below_label) + 1.6)

    def story_height(self, blocks: Sequence[Block], size: float) -> float:
        """Height of `story(blocks, size)` without drawing anything (same spacing rules)."""
        e = self.era
        lh = size * 0.5
        total = 0.0

        def measure(width: float, h: float, text: str, align: str = "L") -> float:
            height = self.multi_cell(
                width, h, text, align=align, markdown=True, dry_run=True, output="HEIGHT"
            )
            assert isinstance(height, float | int)
            return float(height)

        for block in blocks:
            match block.kind:
                case "h":
                    self.use_font(e.heading_font, "B", size + 1.5, e.accent)
                    total += 1.8 + measure(self.epw, lh + 0.6, block.text)
                case "li":
                    self.use_font(e.body_font, "", size, e.ink)
                    total += 0.6 + measure(self.epw - 6, lh, block.text)
                case "quote":
                    self.use_font(e.body_font, "I", size, e.muted)
                    total += lh * 0.6 + measure(self.epw - 6, lh, block.text)
                case _:
                    self.use_font(e.body_font, "", size, e.ink)
                    total += lh * 0.6 + measure(self.epw, lh, block.text, "J")
        return total

    def story(self, blocks: Sequence[Block], size: float) -> None:
        e = self.era
        lh = size * 0.5
        for block in blocks:
            match block.kind:
                case "h":
                    self.ln(1)
                    self.use_font(e.heading_font, "B", size + 1.5, e.accent)
                    self.text_block(lh + 0.6, block.text, markdown=True)
                    self.ln(0.8)
                case "li":
                    self.use_font(e.body_font, "", size, e.ink)
                    y = self.get_y()
                    self.set_x(self.l_margin + 2)
                    self.cell(4, lh, "•")
                    self.set_xy(self.l_margin + 6, y)
                    self.multi_cell(
                        self.epw - 6, lh, block.text, markdown=True,
                        new_x=XPos.LMARGIN, new_y=YPos.NEXT,
                    )  # fmt: skip
                    self.ln(0.6)
                case "quote":
                    self.use_font(e.body_font, "I", size, e.muted)
                    y = self.get_y()
                    self.set_x(self.l_margin + 6)
                    self.multi_cell(
                        self.epw - 6, lh, block.text, markdown=True,
                        new_x=XPos.LMARGIN, new_y=YPos.NEXT,
                    )  # fmt: skip
                    if self.get_y() > y:  # not split over a page
                        with self.local_context(fill_color=e.accent):
                            self.rect(self.l_margin + 1, y + 0.6, 0.9, self.get_y() - y - 1.2, "F")
                    self.ln(lh * 0.6)
                case _:
                    self.use_font(e.body_font, "", size, e.ink)
                    self.text_block(lh, block.text, align="J", markdown=True)
                    self.ln(lh * 0.6)


def format_day(d: date, lang: Language) -> str:
    return format_date(PartialDate(d.year, d.month, d.day, DatePrecision.exact), lang)


def render_book(
    meta: BookMeta,
    people: Sequence[BookPerson],
    image_for: Callable[[BookPerson], PreparedImage | None],
) -> bytes:
    """Render the whole album. `image_for` returns the prepared main photo of a person (it is
    called once per person, in page order, so images need not all be in memory at once)."""
    book = _Book(meta)
    book.branch_colors = branches.assign(p.branch for p in people)
    book.cover(people)
    book.era = TIMELESS
    book.contents(len(people))
    book.colophon(len(people))
    book.first_numbered = book.page_no() + 1
    book.patterned = True
    for person in people:
        book.spread(person, image_for(person))
    book.credits()
    return bytes(book.output())
