"""Turn an uploaded file into plain text.

PDFs with a text layer are read directly; scanned PDFs and images go through
Tesseract. All processing is local - no document leaves the machine.
"""
from __future__ import annotations

import io
from pathlib import Path

from app import config

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}


def preprocess(img):
    """Classic scan clean-up before OCR: grayscale, upscale small images, remove speckle noise,
    stretch contrast. Toggle with OCR_PREPROCESS=0 (ablation in eval/experiments.py)."""
    from PIL import ImageFilter, ImageOps
    img = img.convert("L")
    w, h = img.size
    if w < 1600:
        f = 1600 / w
        img = img.resize((int(w * f), int(h * f)), 3)          # 3 = BICUBIC
    img = img.filter(ImageFilter.MedianFilter(3))
    return ImageOps.autocontrast(img, cutoff=1)


def _ocr_image(img) -> str:
    import pytesseract
    if config.OCR_PREPROCESS:
        img = preprocess(img)
    return pytesseract.image_to_string(img, lang=config.OCR_LANG, config=f"--psm {config.OCR_PSM}")


def extract_text(filename: str, data: bytes) -> str:
    ext = Path(filename).suffix.lower()
    if ext in {".txt", ".md"}:
        return data.decode("utf-8", errors="replace")
    if ext == ".pdf":
        import pdfplumber
        parts: list[str] = []
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for page in pdf.pages:
                text = page.extract_text() or ""
                if len(text.strip()) < 20:          # probably a scan -> OCR the page
                    img = page.to_image(resolution=300).original
                    text = _ocr_image(img)
                parts.append(text)
        return "\n".join(parts)
    if ext in IMAGE_EXT:
        from PIL import Image
        return _ocr_image(Image.open(io.BytesIO(data)))
    raise ValueError(f"Unsupported file type: {ext}")
