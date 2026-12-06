"""Image validation and preprocessing shared by training and inference.

Keeping one implementation guarantees the model sees identically prepared pixels
in both places.
"""

import io
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from freshness import IMAGE_SIZE

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
MIN_SIDE_PX = 64
MAX_PIXELS = 40_000_000  # rejects decompression bombs well before PIL's own limit
PAD_COLOR = (255, 255, 255)  # FruQ-DB backgrounds are mostly white


class ImageValidationError(ValueError):
    """Raised for unsupported, corrupt or unusable images. Message is safe to show users."""


def load_image(source: bytes | str | Path) -> Image.Image:
    """Open and validate an image from bytes or a path; returns an RGB PIL image."""
    if not isinstance(source, bytes) and not Path(source).is_file():
        raise ImageValidationError(f"File not found: {source}")
    try:
        fp = io.BytesIO(source) if isinstance(source, bytes) else source
        with Image.open(fp) as probe:
            fmt = probe.format
            width, height = probe.size
            probe.verify()  # detects truncated/corrupt files
        if fmt not in ALLOWED_FORMATS:
            raise ImageValidationError(f"Unsupported image format '{fmt}'. Use JPEG, PNG or WEBP.")
        if width * height > MAX_PIXELS:
            raise ImageValidationError("Image resolution is too large.")
        if min(width, height) < MIN_SIDE_PX:
            raise ImageValidationError(f"Image is too small; minimum side is {MIN_SIDE_PX}px.")
        fp = io.BytesIO(source) if isinstance(source, bytes) else source
        with Image.open(fp) as img:  # verify() invalidates the image, so reopen
            # Phone photos are often stored sideways with an EXIF "Orientation" tag; apply it so the
            # model sees the photo upright, as the user does. (Training images carry no such tag.)
            return ImageOps.exif_transpose(img).convert("RGB")
    except ImageValidationError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise ImageValidationError("File is not a readable image.") from exc


def to_model_input(img: Image.Image) -> np.ndarray:
    """Letterbox to a square on PAD_COLOR, resize to IMAGE_SIZE; float32 HxWx3 in [0, 255].

    MobileNetV3 in Keras rescales internally, so no further normalisation is applied here.
    """
    side = max(img.size)
    canvas = Image.new("RGB", (side, side), PAD_COLOR)
    canvas.paste(img, ((side - img.width) // 2, (side - img.height) // 2))
    resized = canvas.resize(IMAGE_SIZE, Image.Resampling.BILINEAR)
    return np.asarray(resized, dtype=np.float32)
