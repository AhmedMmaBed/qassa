"""Safe serving and validation of user-uploaded files (KYC identity documents, contracts, images).

Security goals:
- Sensitive documents are never cached by browsers, proxies or messaging-app link scanners.
- They are sent as downloads (Content-Disposition: attachment), never rendered inline on the API origin,
  so a file whose bytes are HTML cannot run as a same-origin page.
- They are never indexed by search engines or link-preview crawlers.
- Uploads are validated by their actual content (magic bytes), not only by the filename extension.
"""
from django.http import FileResponse

# Leading bytes that identify the formats Qassa accepts for KYC / documents.
_MAGIC = {
    "pdf": [b"%PDF-"],
    "png": [b"\x89PNG\r\n\x1a\n"],
    "jpg": [b"\xff\xd8\xff"],
    "webp": [b"RIFF"],  # followed by "WEBP" at offset 8; checked below
    "gif": [b"GIF87a", b"GIF89a"],
}


def sniff(head: bytes) -> str | None:
    """Return a short format name for the given leading bytes, or None if unrecognised."""
    for name, sigs in _MAGIC.items():
        for sig in sigs:
            if head.startswith(sig):
                if name == "webp" and head[8:12] != b"WEBP":
                    continue
                return name
    return None


def validate_upload(f, allowed: set[str]) -> str:
    """Check the file's real content against `allowed` (e.g. {"pdf","jpg","png","webp"}).

    Returns the detected format. Raises DomainError(code="kyc_file_type") if the content does not match an
    allowed type, regardless of the filename. Rewinds the file pointer so the caller can still store it.
    """
    from apps.core.errors import DomainError
    pos = f.tell() if hasattr(f, "tell") else 0
    head = f.read(32)
    try:
        f.seek(pos)
    except (OSError, ValueError):
        pass
    fmt = sniff(head if isinstance(head, bytes) else bytes(head))
    norm = {"jpeg": "jpg"}
    allowed_norm = {norm.get(a.lstrip("."), a.lstrip(".")) for a in allowed}
    if fmt is None or fmt not in allowed_norm:
        raise DomainError(code="kyc_file_type")
    return fmt


def secure_file_response(fileobj, *, filename: str, content_type: str | None = None,
                         attachment: bool = True) -> FileResponse:
    """FileResponse for a sensitive document: no caching, no indexing, download (not inline) by default."""
    r = FileResponse(fileobj, as_attachment=attachment, filename=filename)
    if content_type:
        r["Content-Type"] = content_type
    r["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    r["Pragma"] = "no-cache"
    r["X-Content-Type-Options"] = "nosniff"
    r["X-Robots-Tag"] = "noindex, nofollow, noarchive"
    r["Referrer-Policy"] = "no-referrer"
    return r
