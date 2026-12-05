# -*- coding: utf-8 -*-
"""Image clean-up before OCR, using Pillow only.

Steps: apply the camera orientation, flatten transparency, grey scale, upscale
small images, stretch contrast, remove salt-and-pepper noise, straighten a
tilted page. Every step is cheap and has no native dependency.
"""
from PIL import Image, ImageFilter, ImageOps, ImageStat

MAX_PIXELS = 50_000_000      # refuse decompression bombs
TARGET_WIDTH = 1800          # small phone/scans are upscaled to about this width
MAX_SKEW = 10.0              # degrees searched on each side
SKEW_STEP = 0.5


def open_image(fileobj):
    """Open an image safely and normalise its orientation."""
    img = Image.open(fileobj)
    if img.width * img.height > MAX_PIXELS:
        raise ValueError("image too large")
    img.load()
    try:
        img = ImageOps.exif_transpose(img)
    except Exception:  # broken EXIF block: keep the image as is
        pass
    return img


def to_grey(img):
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        img = Image.alpha_composite(bg, rgba)
    return img.convert("L")


def _row_variance(binary):
    """Variance of the row sums: high when text lines are horizontal."""
    rows = binary.resize((1, binary.height), Image.BOX)
    values = list(rows.get_flattened_data() if hasattr(rows, "get_flattened_data") else rows.getdata())
    mean = sum(values) / len(values)
    return sum((v - mean) ** 2 for v in values) / len(values)


def estimate_skew(img, max_angle=MAX_SKEW, step=SKEW_STEP):
    """Return the angle (degrees, counter-clockwise positive) to rotate the
    image by so that its text lines become horizontal."""
    small = to_grey(img)
    if small.width > 600:
        ratio = 600.0 / small.width
        small = small.resize((600, max(1, int(small.height * ratio))), Image.LANCZOS)
    mean = ImageStat.Stat(small).mean[0]
    threshold = mean * 0.85
    binary = small.point(lambda p: 255 if p < threshold else 0)
    best_angle, best_score = 0.0, -1.0
    steps = int(round(max_angle / step))
    for i in range(-steps, steps + 1):
        angle = i * step
        rotated = binary.rotate(angle, resample=Image.BILINEAR, expand=True, fillcolor=0)
        score = _row_variance(rotated)
        if score > best_score:
            best_angle, best_score = angle, score
    return best_angle


def clean_image(img, deskew=True):
    """Return a cleaned grey-scale image ready for OCR."""
    grey = to_grey(img)
    if grey.width < TARGET_WIDTH:
        ratio = TARGET_WIDTH / float(grey.width)
        grey = grey.resize((TARGET_WIDTH, int(grey.height * ratio)), Image.LANCZOS)
    grey = ImageOps.autocontrast(grey, cutoff=1)
    grey = grey.filter(ImageFilter.MedianFilter(3))
    if deskew:
        angle = estimate_skew(grey)
        if abs(angle) >= 0.4:
            grey = grey.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=255)
    return grey
