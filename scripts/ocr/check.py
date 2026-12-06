"""Run a local readback check against the same isolated worker as the service."""

import io
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def main():
    page = Image.new("RGB", (1550, 500), "white")
    painter = ImageDraw.Draw(page)
    try:
        font = ImageFont.truetype("arial.ttf", 45)
    except OSError:
        font = ImageFont.load_default(size=45)
    painter.multiline_text(
        (50, 40),
        "PROCUREMENT EVIDENCE\nOrganization: Example Industries\nTurnover: 4200000",
        font=font,
        fill="black",
        spacing=20,
    )
    png = io.BytesIO()
    page.save(png, "PNG")
    worker = Path(__file__).with_name("recognize.py")
    process = subprocess.run(
        [sys.executable, str(worker)],
        input=png.getvalue(),
        capture_output=True,
        timeout=45,
    )
    if process.returncode:
        sys.exit(process.stderr.decode(errors="replace"))
    result = json.loads(process.stdout)
    if "Example Industries" not in result["text"] or "4200000" not in result["text"]:
        sys.exit(
            "OCR failed to recover the expected organization and turnover from the scan."
        )
    if not result["words"] or not all(
        len(word["bbox"]) == 4 for word in result["words"]
    ):
        sys.exit("OCR returned incomplete evidence bounding boxes.")
    print(
        json.dumps(
            {key: result[key] for key in ("engine", "confidence", "text")}, indent=2
        )
    )


if __name__ == "__main__":
    main()
