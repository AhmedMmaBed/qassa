"""Service photos for the customer app: any common image in, one resized JPEG out (keeps the PWA light)."""
import io
import uuid

from django.core.files.base import ContentFile

from apps.core.errors import DomainError
from apps.tenancy.services.review import check_pictures

MAX_IN = 8 * 1024 * 1024
MAX_PIXELS = 40_000_000  # ~40 MP: refuse decompression-bomb images (tiny file, enormous dimensions)
SIDE = 900
PASSES = 25              # a picture that arrives in passes has about ten; hundreds only keep the server busy


def to_jpeg(f, side=SIDE, quality=82, most=MAX_IN) -> bytes:
    """Check and resize a picture and write it afresh, so nothing hidden in the file (place, phone model) goes along."""
    if f.size > most:
        raise DomainError(code="image_too_big")
    from PIL import Image, ImageOps, UnidentifiedImageError
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS  # Pillow raises DecompressionBombError beyond this
    try:
        img = Image.open(f)
        w, h = img.size
        if w * h > MAX_PIXELS:
            raise DomainError(code="image_invalid")
        if img.format in ("JPEG", "MPO"):
            f.seek(0)
            passes = f.read().count(b"\xff\xda")
            f.seek(0)
            if passes > PASSES:
                raise DomainError(code="image_invalid")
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
