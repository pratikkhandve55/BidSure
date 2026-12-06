"""Recognize one rendered English page. Read a PNG on stdin and emit JSON on stdout.

The calling job owns the subprocess timeout. Word boxes use pixel coordinates
on the supplied image. A null confidence means the engine did not expose it.
"""

import io
import json
import os
import sys
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[2]
MAX_BYTES = 32 * 1024 * 1024
MAX_PIXELS = 24_000_000


def tessdata_directory():
    configured = os.getenv("TESSDATA_PREFIX")
    location = Path(configured) if configured else ROOT / ".runtime" / "tessdata"
    if not (location / "eng.traineddata").is_file():
        raise ValueError(
            "English OCR model is unavailable. Run scripts/setup-ocr.ps1 or set TESSDATA_PREFIX."
        )
    return str(location)


def native_ocr(image, model_dir, tesserocr):
    with tesserocr.PyTessBaseAPI(path=model_dir, lang="eng") as engine:
        engine.SetImage(image)
        engine.SetSourceResolution(300)
        text = engine.GetUTF8Text()
        words = []
        cursor = engine.GetIterator() if text.strip() else None
        if cursor is not None:
            for item in tesserocr.iterate_level(cursor, tesserocr.RIL.WORD):
                word = item.GetUTF8Text(tesserocr.RIL.WORD)
                if word:
                    words.append(
                        {
                            "text": word,
                            "confidence": round(
                                max(0, min(100, item.Confidence(tesserocr.RIL.WORD)))
                                / 100,
                                4,
                            ),
                            "bbox": item.BoundingBox(tesserocr.RIL.WORD),
                        }
                    )
        return {
            "engine": f"Tesseract {engine.Version()} (tesserocr)",
            "text": text,
            "confidence": engine.MeanTextConf() / 100 if words else None,
            "words": words,
        }


def embedded_ocr(image, model_dir):
    import pymupdf

    encoded = io.BytesIO()
    # MuPDF's built-in Tesseract expects an RGB pixmap without an alpha plane.
    image.convert("RGB").save(encoded, format="PNG", dpi=(300, 300))
    pixmap = pymupdf.Pixmap(encoded.getvalue())
    pixmap.set_dpi(300, 300)
    pdf_bytes = pixmap.pdfocr_tobytes(language="eng", tessdata=model_dir)
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as pdf:
        page = pdf[0]
        scale_x = image.width / page.rect.width
        scale_y = image.height / page.rect.height
        words = [
            {
                "text": word[4],
                "confidence": None,
                "bbox": [
                    round(word[0] * scale_x),
                    round(word[1] * scale_y),
                    round(word[2] * scale_x),
                    round(word[3] * scale_y),
                ],
            }
            for word in page.get_text("words")
        ]
        return {
            "engine": "Tesseract (PyMuPDF)",
            "text": page.get_text(),
            "confidence": None,
            "words": words,
        }


def recognize(data):
    if not data or len(data) > MAX_BYTES:
        raise ValueError(
            "The rendered page is empty or exceeds the 32 MiB OCR input limit."
        )
    model_dir = tessdata_directory()
    with Image.open(io.BytesIO(data), formats=["PNG"]) as source:
        if source.width * source.height > MAX_PIXELS:
            raise ValueError("The rendered page exceeds the 24 megapixel OCR limit.")
        image = ImageOps.autocontrast(ImageOps.grayscale(source))
    try:
        import tesserocr
    except (ImportError, OSError):
        return embedded_ocr(image, model_dir)
    return native_ocr(image, model_dir, tesserocr)


if __name__ == "__main__":
    try:
        result = recognize(sys.stdin.buffer.read(MAX_BYTES + 1))
    except ValueError as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
    except Exception:
        print(
            "The Tesseract engine could not read this page. Check the image and OCR installation.",
            file=sys.stderr,
        )
        sys.exit(1)
    print(json.dumps(result, ensure_ascii=True))
