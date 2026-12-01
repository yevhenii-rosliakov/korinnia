"""Images for the album, sized for the edition: the screen edition uses the web version of a
photo (≈150 dpi on the page), the print edition the original at 300 dpi of the photo box; and
the almost transparent city views behind the pages (`city_background`)."""

from __future__ import annotations

import io
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from PIL import Image, ImageChops, ImageOps
from pillow_heif import register_heif_opener

register_heif_opener()

# Photo box on an A4 page, in mm (see render.PHOTO_BOX).
_BOX_LONG_MM = 230


class Edition(StrEnum):
    view = "view"
    print = "print"


@dataclass(frozen=True, slots=True)
class Quality:
    dpi: int
    jpeg_quality: int

    @property
    def max_side(self) -> int:
        return round(_BOX_LONG_MM / 25.4 * self.dpi)


QUALITY = {Edition.view: Quality(150, 78), Edition.print: Quality(300, 92)}


@dataclass(frozen=True, slots=True)
class PreparedImage:
    data: bytes  # JPEG
    width: int
    height: int


def prepare(raw: bytes, edition: Edition) -> PreparedImage | None:
    """Upright, RGB, no larger than the edition needs, as JPEG. None if Pillow cannot read it."""
    q = QUALITY[edition]
    try:
        with Image.open(io.BytesIO(raw)) as src:
            im = ImageOps.exif_transpose(src)
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                bg = Image.new("RGB", im.size, (255, 255, 255))
                bg.paste(im, mask=im.getchannel("A"))
                im = bg
            elif im.mode != "RGB":
                im = im.convert("RGB")
            im.thumbnail((q.max_side, q.max_side), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            im.save(out, "JPEG", quality=q.jpeg_quality, optimize=True, progressive=False)
            return PreparedImage(out.getvalue(), im.width, im.height)
    except OSError, ValueError, Image.DecompressionBombError:
        return None


# --- City views ---------------------------------------------------------------------------

PAGE_MM = (210.0, 297.0)
BACKGROUND_DPI = {Edition.view: 120, Edition.print: 200}
# Darkest tone of a city view, as a share of the era's ink over the paper: "almost
# transparent" — the text on top stays fully readable.
BACKGROUND_STRENGTH = 0.40
# The view takes at most this share of the page height, at the bottom, fading out upwards.
BACKGROUND_HEIGHT = 0.62


def _ramp(size: int, length: int, *, reverse: bool = False) -> Image.Image:
    """A 1-px wide "L" strip: 0 → 255 over `length` pixels, then 255 (or the reverse)."""
    strip = Image.new("L", (1, size))
    for i in range(size):
        v = min(255, round(255 * i / max(1, length)))
        strip.putpixel((0, size - 1 - i if reverse else i), v)
    return strip


def city_background(
    path: Path, paper: tuple[int, int, int], ink: tuple[int, int, int], edition: Edition
) -> bytes:
    """A whole page of `paper` colour with the city view printed faintly in `ink` across its
    lower part, fading out towards the top and the side edges; JPEG."""
    dpi = BACKGROUND_DPI[edition]
    w, h = (round(mm / 25.4 * dpi) for mm in PAGE_MM)
    with Image.open(path) as src:
        view = src.convert("L")
    view = view.resize((w, max(1, round(view.height * w / view.width))), Image.Resampling.LANCZOS)
    max_h = round(h * BACKGROUND_HEIGHT)
    if view.height > max_h:  # keep the middle band, where the buildings usually are
        top = (view.height - max_h) // 2
        view = view.crop((0, top, w, top + max_h))
    band = view.height
    # Darkness of the view (black = 255), weighted by a fade from the top of the band and a
    # softer one at the left / right edges.
    dark = ImageOps.invert(view)
    vertical = _ramp(band, round(band * 0.55)).resize((w, band))
    edge = round(w * 0.12)
    left = _ramp(w, edge).transpose(Image.Transpose.ROTATE_90).resize((w, 1))
    right = _ramp(w, edge, reverse=True).transpose(Image.Transpose.ROTATE_90).resize((w, 1))
    sides = ImageChops.multiply(left, right).resize((w, band))
    alpha = ImageChops.multiply(ImageChops.multiply(dark, vertical), sides)
    alpha = alpha.point(lambda v: round(v * BACKGROUND_STRENGTH))
    mask = Image.new("L", (w, h), 0)
    mask.paste(alpha, (0, h - band))
    page = Image.composite(Image.new("RGB", (w, h), ink), Image.new("RGB", (w, h), paper), mask)
    out = io.BytesIO()
    page.save(out, "JPEG", quality=88, optimize=True)
    return out.getvalue()
