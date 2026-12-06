import io

import numpy as np
import pytest
from PIL import Image

from freshness import IMAGE_SIZE
from freshness.preprocessing import ImageValidationError, load_image, to_model_input


def image_bytes(size=(200, 100), fmt="PNG", color=(200, 30, 30)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format=fmt)
    return buf.getvalue()


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
def test_accepts_supported_formats(fmt):
    assert load_image(image_bytes(fmt=fmt)).mode == "RGB"


def test_converts_non_rgb_to_rgb():
    buf = io.BytesIO()
    Image.new("RGBA", (100, 100), (0, 255, 0, 128)).save(buf, format="PNG")
    assert load_image(buf.getvalue()).mode == "RGB"


def test_rejects_unsupported_format():
    with pytest.raises(ImageValidationError, match="Unsupported"):
        load_image(image_bytes(fmt="BMP"))


@pytest.mark.parametrize("payload", [b"", b"not an image", image_bytes()[:60]])
def test_rejects_corrupt_or_non_image(payload):
    with pytest.raises(ImageValidationError):
        load_image(payload)


def test_missing_path_reports_not_found(tmp_path):
    with pytest.raises(ImageValidationError, match="File not found"):
        load_image(tmp_path / "missing.webp")


def test_accepts_path_with_uppercase_extension(tmp_path):
    path = tmp_path / "photo.WEBP"
    path.write_bytes(image_bytes(fmt="WEBP"))
    assert load_image(path).mode == "RGB"


def test_rejects_too_small():
    with pytest.raises(ImageValidationError, match="too small"):
        load_image(image_bytes(size=(32, 300)))


def test_model_input_is_letterboxed_square():
    arr = to_model_input(load_image(image_bytes(size=(400, 200))))
    assert arr.shape == (*IMAGE_SIZE, 3)
    assert arr.dtype == np.float32
    # Wide image: top rows are white padding, centre row is the red content.
    assert tuple(arr[0, IMAGE_SIZE[1] // 2]) == (255.0, 255.0, 255.0)
    assert arr[IMAGE_SIZE[0] // 2, IMAGE_SIZE[1] // 2, 0] > 150
    assert arr[IMAGE_SIZE[0] // 2, IMAGE_SIZE[1] // 2, 1] < 100


def test_exif_orientation_is_applied():
    # A 200x100 photo tagged "rotate 90" (Orientation 6) is shown upright as 100x200.
    buf = io.BytesIO()
    exif = Image.Exif()
    exif[0x0112] = 6
    Image.new("RGB", (200, 100), (200, 30, 30)).save(buf, format="JPEG", exif=exif)
    assert load_image(buf.getvalue()).size == (100, 200)
    assert load_image(image_bytes(size=(200, 100))).size == (200, 100)  # untagged images unchanged


def test_rejects_too_many_pixels(monkeypatch):
    # Decompression-bomb guard: checked from the header, before pixels are decoded.
    import freshness.preprocessing as pre

    monkeypatch.setattr(pre, "MAX_PIXELS", 10_000)
    with pytest.raises(ImageValidationError, match="too large"):
        load_image(image_bytes(size=(200, 100)))
