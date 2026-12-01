"""Photos for the book, sized for the edition: the screen edition uses the web version
(≈150 dpi on the page), the print edition the original at 300 dpi of the photo box."""

from __future__ import annotations

import io
from dataclasses import dataclass
from enum import StrEnum

from PIL import Image, ImageOps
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
