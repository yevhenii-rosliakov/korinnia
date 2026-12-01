"""Page styles of the family book, one per period of history: a person's pages are dressed in
the style of the years they lived (D119): a faint, see-through pattern of the era over the whole
page, a border ornament and a photo frame. Everything is drawn as vectors (no image assets), so
it is sharp at any print size.

The era is chosen by the middle of the person's life: (birth + death) / 2, or birth + 30 when
only the birth is known (death − 30 for only a death). Unknown dates get the "timeless" style.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fpdf import FPDF

RGB = tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class Era:
    key: str
    until: int | None  # last year of the period (None: open-ended)
    paper: RGB
    ink: RGB  # body text
    accent: RGB  # ornaments, headings
    muted: RGB  # captions, labels
    heading_font: str  # font family registered by the renderer
    body_font: str
    # Ornament of every page of the era: draw(pdf, page_w, page_h, inset).
    ornament: Callable[[FPDF, float, float, float], None]
    # Frame around the main photo: frame(pdf, x, y, w, h, over) is called before the photo
    # is placed (over=False) and after it (over=True, e.g. photo corners on top of the print).
    frame: Callable[[FPDF, float, float, float, float, bool], None]
    # Faint background motif over the whole page: pattern(pdf, page_w, page_h), drawn at
    # PATTERN_OPACITY in the accent colour under everything else. None: plain paper.
    pattern: Callable[[FPDF, float, float], None] | None = None
    # Colour of the photo frame when the person's branch has none (default: the accent).
    frame_color: RGB | None = None


PATTERN_OPACITY = 0.07


def _staggered(w: float, h: float, step: float) -> list[tuple[float, float]]:
    """Centres of a half-drop grid covering the page (every other row shifted half a step)."""
    points = []
    row = 0
    y = step / 2
    while y < h + step / 2:
        x = step / 2 if row % 2 == 0 else step
        while x < w + step / 2:
            points.append((x, y))
            x += step
        y += step * 0.866
        row += 1
    return points


# --- Background patterns ------------------------------------------------------------------


def _damask(pdf: FPDF, w: float, h: float) -> None:
    """19th century: four-petal rosettes, like a damask wallpaper."""
    for cx, cy in _staggered(w, h, 17):
        for dx, dy, ew, eh in ((0, -2.6, 1.8, 3.4), (0, 2.6, 1.8, 3.4), (-2.6, 0, 3.4, 1.8),
                               (2.6, 0, 3.4, 1.8)):  # fmt: skip
            pdf.ellipse(cx + dx - ew / 2, cy + dy - eh / 2, ew, eh, style="F")
        pdf.circle(x=cx, y=cy, radius=0.8, style="F")


def _lilies(pdf: FPDF, w: float, h: float) -> None:
    """1880–1917: lily sprigs on whiplash stems."""
    pdf.set_line_width(0.35)
    for cx, cy in _staggered(w, h, 22):
        pdf.bezier([(cx - 4, cy + 6), (cx - 6, cy + 1), (cx + 3, cy + 2), (cx, cy - 4)])
        pdf.ellipse(cx - 1, cy - 7, 2, 3.6, style="F")
        pdf.ellipse(cx - 4.2, cy + 0.6, 3, 1.4, style="F")


def _fans(pdf: FPDF, w: float, h: float) -> None:
    """1918–1945: overlapping fan scales with concentric rings."""
    pdf.set_line_width(0.3)
    step = 14.0
    row = 0
    y = 0.0
    while y < h + step:
        x = 0.0 if row % 2 == 0 else step / 2
        while x < w + step:
            for r in (step / 2, step / 2 - 2, step / 2 - 4):
                pdf.arc(x - r, y - r, 2 * r, 180, 360, style="D")
            x += step
        y += step / 2
        row += 1


def _atomic(pdf: FPDF, w: float, h: float) -> None:
    """1946–1990: mid-century atomic stars and small circles."""
    pdf.set_line_width(0.3)
    for i, (cx, cy) in enumerate(_staggered(w, h, 20)):
        if i % 2:
            pdf.circle(x=cx, y=cy, radius=1.6, style="D")
            continue
        for dx, dy in ((3, 0), (0, 3), (2.1, 2.1), (2.1, -2.1)):
            pdf.line(cx - dx, cy - dy, cx + dx, cy + dy)
        pdf.circle(x=cx, y=cy, radius=0.7, style="F")


def _dots(pdf: FPDF, w: float, h: float) -> None:
    """1991–today: a fine dot grid."""
    step = 7.0
    y = step / 2
    while y < h:
        x = step / 2
        while x < w:
            pdf.circle(x=x, y=y, radius=0.35, style="F")
            x += step
        y += step


# --- Ornaments ----------------------------------------------------------------------------


def _double_rule(pdf: FPDF, w: float, h: float, inset: float) -> None:
    """19th century: a thin + thick rule with small rosettes in the corners."""
    pdf.set_line_width(0.9)
    pdf.rect(inset, inset, w - 2 * inset, h - 2 * inset)
    pdf.set_line_width(0.25)
    d = 2.2
    pdf.rect(inset + d, inset + d, w - 2 * (inset + d), h - 2 * (inset + d))
    for cx, cy in ((inset, inset), (w - inset, inset), (inset, h - inset), (w - inset, h - inset)):
        pdf.set_line_width(0.3)
        pdf.circle(x=cx, y=cy, radius=2.6, style="DF")
        pdf.circle(x=cx, y=cy, radius=1.1, style="D")


def _nouveau(pdf: FPDF, w: float, h: float, inset: float) -> None:
    """1880–1917: a fine frame with whiplash curls and leaves growing from the corners."""
    pdf.set_line_width(0.3)
    pdf.rect(inset, inset, w - 2 * inset, h - 2 * inset)
    arm = 24.0
    for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        x0 = inset if sx > 0 else w - inset
        y0 = inset if sy > 0 else h - inset
        pdf.set_line_width(0.6)
        # Two curls: along the top/bottom edge and along the side.
        pdf.bezier(
            [
                (x0, y0),
                (x0 + sx * arm * 0.4, y0 + sy * arm * 0.9),
                (x0 + sx * arm * 0.9, y0 + sy * 0.2),
                (x0 + sx * arm * 1.3, y0 + sy * arm * 0.35),
            ]
        )
        pdf.bezier(
            [
                (x0, y0),
                (x0 + sx * arm * 0.9, y0 + sy * arm * 0.4),
                (x0 + sx * 0.2, y0 + sy * arm * 0.9),
                (x0 + sx * arm * 0.35, y0 + sy * arm * 1.3),
            ]
        )
        # Leaves at the curl ends, a bud in the corner.
        pdf.ellipse(x0 + sx * arm * 1.3 - 1.6, y0 + sy * arm * 0.35 - 0.9, 3.2, 1.8, style="F")
        pdf.ellipse(x0 + sx * arm * 0.35 - 0.9, y0 + sy * arm * 1.3 - 1.6, 1.8, 3.2, style="F")
        pdf.circle(x=x0 + sx * 5, y=y0 + sy * 5, radius=1.4, style="F")
    # A small lily at the middle of the bottom edge.
    cx, cy = w / 2, h - inset
    pdf.set_line_width(0.4)
    for dx in (-5.0, 5.0):
        pdf.bezier([(cx, cy), (cx + dx * 0.2, cy - 5), (cx + dx, cy - 4), (cx + dx * 1.2, cy - 1)])
    pdf.ellipse(cx - 1.2, cy - 7, 2.4, 5, style="F")


def _deco(pdf: FPDF, w: float, h: float, inset: float) -> None:
    """1918–1945: stepped corners, triple lines and a sunburst at the top."""
    pdf.set_line_width(0.5)
    pdf.rect(inset, inset, w - 2 * inset, h - 2 * inset)
    pdf.set_line_width(0.2)
    for d in (2.0, 3.4):
        pdf.rect(inset + d, inset + d, w - 2 * (inset + d), h - 2 * (inset + d))
    step = 3.5
    for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        x0 = inset if sx > 0 else w - inset
        y0 = inset if sy > 0 else h - inset
        for i in range(3):
            s = step * (i + 1)
            x = x0 if sx > 0 else x0 - s
            y = y0 if sy > 0 else y0 - s
            pdf.rect(x, y, s, s, style="F" if i == 0 else "D")
    # Sunburst: a fan of rays above the top edge's middle.
    cx, cy = w / 2, inset + 3.4
    pdf.set_line_width(0.25)
    for i in range(13):
        frac = i / 12
        dx = (frac - 0.5) * 34
        pdf.line(cx, cy + 9, cx + dx, cy + 0.6)
    pdf.circle(x=cx, y=cy + 9, radius=2.2, style="F")


def _album(pdf: FPDF, w: float, h: float, inset: float) -> None:
    """1946–1990: a family photo album page: card-coloured paper and a dashed margin line."""
    pdf.set_line_width(0.3)
    with pdf.local_context(dash_pattern={"dash": 1.2, "gap": 1.2}):
        pdf.rect(inset + 1, inset + 1, w - 2 * (inset + 1), h - 2 * (inset + 1))
    pdf.rect(inset - 3, h - inset - 1, 18, 2.2, style="F")  # a coloured tab at the bottom


def _modern(pdf: FPDF, w: float, h: float, inset: float) -> None:
    """1991–today: white space, a thin accent bar at the top."""
    pdf.rect(inset, inset - 6, 26, 1.4, style="F")


def _timeless(pdf: FPDF, w: float, h: float, inset: float) -> None:
    pdf.set_line_width(0.3)
    pdf.rect(inset, inset, w - 2 * inset, h - 2 * inset)


# --- Photo frames -------------------------------------------------------------------------


def _frame_cabinet(pdf: FPDF, x: float, y: float, w: float, h: float, over: bool) -> None:
    """A cabinet card: a broad mat with a rounded double border."""
    if over:
        return
    m = 5.0
    pdf.set_line_width(0.6)
    pdf.rect(x - m, y - m, w + 2 * m, h + 2 * m, round_corners=True, corner_radius=3)
    pdf.set_line_width(0.2)
    pdf.rect(x - 1.5, y - 1.5, w + 3, h + 3)


def _frame_line(pdf: FPDF, x: float, y: float, w: float, h: float, over: bool) -> None:
    if over:
        return
    pdf.set_line_width(0.35)
    pdf.rect(x - 2.5, y - 2.5, w + 5, h + 5)


def _frame_deco(pdf: FPDF, x: float, y: float, w: float, h: float, over: bool) -> None:
    if over:
        return
    pdf.set_line_width(0.6)
    pdf.rect(x - 3, y - 3, w + 6, h + 6)
    pdf.set_line_width(0.2)
    pdf.rect(x - 5, y - 5, w + 10, h + 10)
    for cx, cy in ((x - 5, y - 5), (x + w + 5, y - 5), (x - 5, y + h + 5), (x + w + 5, y + h + 5)):
        pdf.rect(cx - 1.5, cy - 1.5, 3, 3, style="F")


def _frame_corners(pdf: FPDF, x: float, y: float, w: float, h: float, over: bool) -> None:
    """A print with a white border held by four black photo corners."""
    b = 3.5
    if not over:
        with pdf.local_context(fill_color=(255, 255, 255)):
            pdf.rect(x - b, y - b, w + 2 * b, h + 2 * b, style="F")
        return
    c = 11.0
    ox, oy = x - b - 1, y - b - 1
    ow, oh = w + 2 * b + 2, h + 2 * b + 2
    # In the current fill colour: black, or the person's branch colour.
    pdf.polygon([(ox, oy), (ox + c, oy), (ox, oy + c)], style="F")
    pdf.polygon([(ox + ow, oy), (ox + ow - c, oy), (ox + ow, oy + c)], style="F")
    pdf.polygon([(ox, oy + oh), (ox + c, oy + oh), (ox, oy + oh - c)], style="F")
    pdf.polygon([(ox + ow, oy + oh), (ox + ow - c, oy + oh), (ox + ow, oy + oh - c)], style="F")


def _frame_none(pdf: FPDF, x: float, y: float, w: float, h: float, over: bool) -> None:
    return


ERAS: tuple[Era, ...] = (
    Era(
        "imperial", 1879, (243, 234, 214), (66, 47, 32), (128, 86, 46), (122, 101, 80),
        "serif", "serif", _double_rule, _frame_cabinet, _damask,
    ),
    Era(
        "nouveau", 1917, (245, 240, 224), (52, 58, 40), (116, 112, 58), (110, 108, 84),
        "serif", "serif", _nouveau, _frame_line, _lilies,
    ),
    Era(
        "deco", 1945, (247, 244, 236), (28, 28, 32), (168, 132, 56), (100, 96, 90),
        "sans-condensed", "serif", _deco, _frame_deco, _fans,
    ),
    Era(
        "album", 1990, (234, 232, 220), (50, 46, 42), (160, 62, 48), (112, 104, 96),
        "serif", "serif", _album, _frame_corners, _atomic, (40, 38, 36),
    ),
    Era(
        "modern", None, (253, 253, 251), (33, 37, 41), (47, 111, 94), (110, 116, 120),
        "sans", "sans", _modern, _frame_none, _dots,
    ),
)  # fmt: skip
TIMELESS = Era(
    "timeless", None, (250, 247, 240), (45, 42, 38), (96, 84, 66), (120, 112, 100),
    "serif", "serif", _timeless, _frame_line,
)  # fmt: skip
BY_KEY = {e.key: e for e in (*ERAS, TIMELESS)}


def reference_year(birth: int | None, death: int | None, *, living: bool, today: int) -> int | None:
    """The year that best stands for a life: its middle."""
    if birth is not None:
        end = death if death is not None else (today if living else birth + 60)
        return (birth + min(max(end, birth), today)) // 2
    if death is not None:
        return death - 30
    return None


def era_for(year: int | None) -> Era:
    if year is None:
        return TIMELESS
    return next(e for e in ERAS if e.until is None or year <= e.until)


# A modern page has no photo frame; a person with a branch colour gets this thin line instead.
FRAME_LINE = _frame_line
NO_FRAME = _frame_none
