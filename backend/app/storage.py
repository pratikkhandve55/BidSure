from pathlib import Path
from typing import Protocol
from uuid import uuid4
from io import BytesIO
import pymupdf
from PIL import Image
from .db import DATA
from .utils import fail

MAX_BYTES = 12 * 1024 * 1024
MAX_PAGES = 30
MAX_PIXELS = 20_000_000


class Storage(Protocol):
    def put(self, data: bytes) -> str: ...
    def path(self, key: str) -> Path: ...


class LocalStorage:
    def __init__(self):
        self.directory = DATA / "private"
        self.directory.mkdir(parents=True, exist_ok=True)

    def put(self, data):
        key = uuid4().hex
        self.path(key).write_bytes(data)
        return key

    def path(self, key):
        if len(key) != 32 or any(c not in "0123456789abcdef" for c in key):
            fail("Unknown file", 404)
        return self.directory / key


storage: Storage = LocalStorage()


def validate(data, mime):
    if not data or len(data) > MAX_BYTES:
        fail("Select a non-empty file up to 12 MB", 413)
    try:
        if data.startswith(b"%PDF-") and mime == "application/pdf":
            with pymupdf.open(stream=data, filetype="pdf") as pdf:
                if pdf.needs_pass or not 1 <= len(pdf) <= MAX_PAGES:
                    fail("PDF must be unlocked and contain 1–30 pages", 422)
            return
        with Image.open(BytesIO(data)) as img:
            if img.format not in ("PNG", "JPEG") or img.get_format_mimetype() != mime:
                fail("File contents and declared type do not match", 415)
            if img.width * img.height > MAX_PIXELS:
                fail("Image exceeds 20 megapixels", 413)
            img.verify()
    except (ValueError, OSError, RuntimeError, Image.DecompressionBombError):
        fail("Unreadable file. Upload a valid PDF, PNG or JPEG.", 415)
