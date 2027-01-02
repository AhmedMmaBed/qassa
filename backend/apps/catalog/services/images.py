"""Service photos for the customer app: any common image in, one resized JPEG out (keeps the PWA light)."""
import io
import re
import uuid

from django.core.files.base import ContentFile

from apps.core.errors import DomainError
from apps.tenancy.services.review import check_pictures

MAX_IN = 8 * 1024 * 1024
MAX_PIXELS = 40_000_000  # ~40 MP: refuse decompression-bomb images (tiny file, enormous dimensions)
SIDE = 900
FORMATS = ("JPEG", "PNG", "WEBP", "GIF", "BMP", "AVIF")     # what phones, browsers and designers give
MAX_PASSES = 30          # a JPEG drawn in passes has about 10
_MARKER = re.compile(rb"\xff+([^\x00\xff])")


def _passes(data: bytes) -> int:
    """In how many passes a JPEG is drawn; stops counting once there are too many. Only the picture itself is read:
    phones put a small preview in the header, and another picture or a short film after the end."""
    at, n = 2, 0
    while n <= MAX_PASSES and (m := _MARKER.search(data, at)):
        kind, at = m[1][0], m.end()
        if kind == 0xD9:                                  # the end
            break
        if kind == 0x01 or 0xD0 <= kind <= 0xD8:          # these stand alone
            continue
        n += kind == 0xDA
        at += max(2, int.from_bytes(data[at:at + 2]))     # the others say how long they are
    return n


def to_jpeg(f, side=SIDE, quality=82) -> bytes:
    """Check and resize a picture and write it afresh, so nothing hidden in the file (place, phone model) goes along."""
    if f.size > MAX_IN:
        raise DomainError(code="image_too_big")
    from PIL import Image, ImageOps, UnidentifiedImageError
    from PIL.JpegImagePlugin import JpegImageFile
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS  # Pillow raises DecompressionBombError beyond this
    try:
        img = Image.open(f, formats=FORMATS)
        w, h = img.size
        if w * h > MAX_PIXELS:
            raise DomainError(code="image_invalid")
        if isinstance(img, JpegImageFile):
            f.seek(0)
            if _passes(f.read()) > MAX_PASSES:
                raise DomainError(code="image_invalid")
            f.seek(0)
        ImageOps.exif_transpose(img, in_place=True)  # also strips orientation EXIF
        if img.mode not in ("RGB", "RGBA", "L", "LA"):      # palettes and the like do not shrink well as they are
            img = img.convert("RGBA" if img.has_transparency_data else "RGB")
        img.thumbnail((side, side))         # before the copies below: a large picture needs its memory once
        if img.has_transparency_data:       # see-through parts become white, not black
            img = img.convert("RGBA")
            img = Image.alpha_composite(Image.new("RGBA", img.size, "white"), img)
        img = img.convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise DomainError(code="image_invalid")
    out = io.BytesIO()
    img.save(out, "JPEG", quality=quality, optimize=True)
    return out.getvalue()


def save_jpeg(obj, f, name=None):
    """Check, resize and attach the picture to obj.image; the caller saves the row."""
    data = to_jpeg(f)
    check_pictures(obj)
    if obj.image:
        obj.image.delete(save=False)
    obj.image.save(name or f"{obj.tenant_id}-{obj.id}-{uuid.uuid4().hex[:8]}.jpg", ContentFile(data), save=False)


def store(service, f):
    save_jpeg(service, f)
    service.image_version += 1
    service.save(update_fields=["image", "image_version"])
    return service


def remove(service):
    if service.image:
        service.image.delete(save=False)
    service.image = ""
    service.image_version += 1
    service.save(update_fields=["image", "image_version"])


def url(service) -> str:
    return f"/api/v1/public/services/{service.id}/image?v={service.image_version}" if service.image else ""
