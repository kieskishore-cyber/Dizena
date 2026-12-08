"""Image MIME and magic-byte validation."""
from __future__ import annotations

from typing import Tuple

# (mime, extensions, magic prefixes)
SIGNATURES = [
    ("image/png", {".png"}, [b"\x89PNG\r\n\x1a\n"]),
    ("image/jpeg", {".jpg", ".jpeg"}, [b"\xff\xd8\xff"]),
    ("image/webp", {".webp"}, [b"RIFF"]),  # RIFF....WEBP
]


ALLOWED_IMAGE_MIMES = {m for m, _, _ in SIGNATURES}
ALLOWED_HTML_MIMES = {"text/html", "application/xhtml+xml", "text/plain"}


def detect_image_mime(data: bytes, filename: str = "") -> Tuple[str, str]:
    """Return (mime, kind) or raise ValueError."""
    if not data or len(data) < 12:
        raise ValueError("File is too small to be a valid image")
    name = (filename or "").lower()
    for mime, exts, magics in SIGNATURES:
        for magic in magics:
            if data.startswith(magic):
                if mime == "image/webp":
                    # RIFF container must contain WEBP
                    if b"WEBP" not in data[:16]:
                        continue
                return mime, "image"
        # extension fallback only if magic matched another? no — require magic
    raise ValueError(
        "Unsupported or invalid image. Allowed: PNG, JPG/JPEG, WebP "
        f"(got filename {filename!r})"
    )


def is_probably_html(data: bytes) -> bool:
    sample = data[:4000].lstrip().lower()
    return sample.startswith(b"<!doctype html") or sample.startswith(b"<html") or b"<html" in sample[:500]
