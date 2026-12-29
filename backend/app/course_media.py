"""Validate and normalize uploaded exam-set cover images."""
import base64
import binascii
from io import BytesIO

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD = 2 * 1024 * 1024
MAX_ENCODED = 4 * ((MAX_UPLOAD + 2) // 3)
MAX_STORED = 400 * 1024


def normalize_cover(encoded: str) -> bytes:
    try:
        if len(encoded) > MAX_ENCODED:
            raise ValueError("too large")
        raw = base64.b64decode(encoded, validate=True)
        if not raw or len(raw) > MAX_UPLOAD:
            raise ValueError("too large")
        with Image.open(BytesIO(raw)) as source:
            if source.format not in {"JPEG", "PNG", "WEBP"} or getattr(source, "is_animated", False):
                raise ValueError("unsupported image")
            if source.width * source.height > 16_000_000:
                raise ValueError("too many pixels")
            source.load()
            image = ImageOps.exif_transpose(source)
            image.thumbnail((1280, 720), Image.Resampling.LANCZOS)
            # Flatten transparency against white and omit EXIF/GPS and other metadata.
            clean = Image.new("RGB", image.size, "white")
            rgba = image.convert("RGBA")
            clean.paste(rgba, mask=rgba.getchannel("A"))
            for quality in (82, 70, 55, 40, 25):
                output = BytesIO()
                clean.save(output, "WEBP", quality=quality, method=4)
                result = output.getvalue()
                if len(result) <= MAX_STORED:
                    return result
    except (ValueError, binascii.Error, OSError, SyntaxError, OverflowError, Image.DecompressionBombError, UnidentifiedImageError):
        pass
    raise HTTPException(422, "Choose a valid static JPG, PNG or WebP image up to 2 MB and 16 megapixels.")
