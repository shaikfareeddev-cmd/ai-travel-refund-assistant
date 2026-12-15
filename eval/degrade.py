"""Controlled scan-quality degradation for robustness experiments.

Level 0 = clean digital render; levels 1-3 add increasingly strong, realistic artefacts of
phone photos / cheap scanners: rotation, blur, down-sampling, salt-and-pepper noise, JPEG
compression and reduced contrast. Every image is generated from a seed, so the dataset is
exactly reproducible.
"""
from __future__ import annotations

import io
import random

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

LEVELS = {
    0: dict(rot=0.0, blur=0.0, scale=1.0, sp=0.0, jpeg=None, contrast=1.0),
    1: dict(rot=1.5, blur=0.7, scale=0.8, sp=0.002, jpeg=60, contrast=0.9),
    2: dict(rot=3.0, blur=1.1, scale=0.6, sp=0.008, jpeg=40, contrast=0.75),
    3: dict(rot=4.5, blur=1.5, scale=0.45, sp=0.02, jpeg=25, contrast=0.6),
}
_FONT = None


def _font():
    global _FONT
    if _FONT is None:
        for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/usr/share/fonts/TTF/DejaVuSansMono.ttf"):
            try:
                _FONT = ImageFont.truetype(f, 22)
                break
            except OSError:
                continue
        _FONT = _FONT or ImageFont.load_default()
    return _FONT


def render(text: str, level: int, seed: int) -> bytes:
    p = LEVELS[level]
    rng = random.Random(seed)
    lines = text.splitlines()
    img = Image.new("L", (900, 60 + 34 * len(lines)), 255)
    d = ImageDraw.Draw(img)
    for k, line in enumerate(lines):
        d.text((30, 30 + 34 * k), line, fill=rng.randint(0, 50), font=_font())
    if p["rot"]:
        img = img.rotate(rng.uniform(-p["rot"], p["rot"]), resample=Image.BILINEAR, fillcolor=255, expand=True)
    if p["scale"] < 1:
        w, h = img.size
        img = img.resize((int(w * p["scale"]), int(h * p["scale"])), Image.BILINEAR)
    if p["blur"]:
        img = img.filter(ImageFilter.GaussianBlur(p["blur"]))
    if p["contrast"] < 1:
        img = ImageEnhance.Contrast(img).enhance(p["contrast"])
    if p["sp"]:
        px = img.load()
        w, h = img.size
        for _ in range(int(w * h * p["sp"])):
            px[rng.randrange(w), rng.randrange(h)] = rng.choice((0, 255))
    buf = io.BytesIO()
    if p["jpeg"]:
        img.save(buf, "JPEG", quality=p["jpeg"])
        img = Image.open(io.BytesIO(buf.getvalue()))
        buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()
