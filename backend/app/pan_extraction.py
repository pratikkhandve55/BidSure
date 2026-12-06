"""Local PAN OCR, field extraction, and deterministic format checks."""

import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import pymupdf


MAX_PAN_PDF_BYTES = 5 * 1024 * 1024
EXTRACTOR_VERSION = "pan-extractor-8"
PAN_PATTERN = re.compile(r"(?<![A-Z0-9])(?:[A-Z]\s*){5}(?:[0-9]\s*){4}[A-Z](?![A-Z0-9])")
DATE_PATTERN = re.compile(r"(?<!\d)(?:\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}-\d{1,2}-\d{1,2}|\d{1,2}\s+[A-Z]{3,9}\s+\d{4})(?!\d)", re.IGNORECASE)
VALID_HOLDER_TYPES = set("PCHABGJLFT")
NAME_LABEL = re.compile(r"\b(?:holder\s+name|name(?:\s+of\s+holder)?)\b", re.IGNORECASE)
DATE_LABEL = re.compile(r"\b(?:date\s+of\s+birth|dob|date\s+of\s+incorporation|incorporation\s+date|birth\s*date)\b", re.IGNORECASE)


def find_english_tessdata() -> str | None:
    """Find the Tesseract data folder, ignoring stale environment values."""
    candidates = [
        os.environ.get("TESSDATA_PREFIX"),
        "/opt/homebrew/opt/tesseract/share/tessdata",
        "/opt/homebrew/share/tessdata",
        "/usr/local/share/tessdata",
        "/usr/share/tesseract-ocr/5/tessdata",
        "/usr/share/tesseract-ocr/4.00/tessdata",
        "/usr/share/tessdata",
    ]
    for candidate in candidates:
        if candidate and (Path(candidate) / "eng.traineddata").is_file():
            return candidate
    return None


def extract_holder_name(lines: list[str]) -> str | None:
    """Extract a likely holder name using label anchors and adjacent OCR lines."""
    for index, line in enumerate(lines):
        # OCR can combine the holder-name and father's-name rows into one line.
        holder_section = re.split(r"\b(?:father(?:['’]s)?|mother(?:['’]s)?|spouse(?:['’]s)?)\s+name\b", line, maxsplit=1, flags=re.IGNORECASE)[0]
        if not NAME_LABEL.search(holder_section):
            continue
        # Handle both "Name: SAMPLE PERSON" and a label followed by a value
        # on one of the next two OCR lines.
        tail = NAME_LABEL.sub(" ", holder_section, count=1).strip(" :-|_")
        candidates = [tail] if tail else []
        candidates.extend(lines[index + 1:index + 3])
        for candidate in candidates:
            candidate = re.split(r"\b(?:father(?:['’]s)?|mother(?:['’]s)?|spouse(?:['’]s)?)\s+name\b", candidate, maxsplit=1, flags=re.IGNORECASE)[0]
            if not candidate or DATE_LABEL.search(candidate) or DATE_PATTERN.search(candidate) or PAN_PATTERN.search(candidate.upper()):
                continue
            cleaned = re.sub(r"[^A-Za-z .'-]", "", candidate).strip(" .'-")
            words = re.sub(r"\s+", " ", cleaned).upper()
            if len(words) >= 2 and len(re.findall(r"[A-Z]+", words)) >= 2:
                return words
    return None


def normalize_date(raw_date: str) -> str | None:
    for date_format in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(raw_date, date_format).date().isoformat()
        except ValueError:
            pass
    return None


def extract_card_date(
    lines: list[str],
    layout_lines: list[dict[str, object]] | None = None,
    page_rect: pymupdf.Rect | None = None,
) -> str | None:
    """Extract a labeled date, with a cautious lower-left PAN layout fallback."""
    for index, line in enumerate(lines):
        if not DATE_LABEL.search(line):
            continue
        for candidate_line in lines[index:index + 3]:
            match = DATE_PATTERN.search(candidate_line)
            if not match:
                continue
            raw_date = match.group(0)
            normalized = normalize_date(raw_date)
            if normalized:
                return normalized
    # On scanned bilingual cards OCR can miss the DOB label but read the date.
    # Use only a unique date in the conventional lower-left PAN-card region.
    if layout_lines and page_rect:
        lower_left_dates: set[str] = set()
        for item in layout_lines:
            x0, y0, _x1, _y1 = item["bbox"]
            if x0 > page_rect.width * 0.38 or y0 < page_rect.height * 0.72:
                continue
            match = DATE_PATTERN.search(str(item["text"]))
            if match:
                normalized = normalize_date(match.group(0))
                if normalized:
                    lower_left_dates.add(normalized)
        if len(lower_left_dates) == 1:
            return lower_left_dates.pop()
    return None


def get_layout_lines(page: pymupdf.Page, textpage: pymupdf.TextPage | None) -> list[dict[str, object]]:
    """Read line geometry for extraction heuristics; never expose OCR text."""
    data = page.get_text("dict", textpage=textpage) if textpage else page.get_text("dict")
    result: list[dict[str, object]] = []
    for block in data.get("blocks", []):
        for line in block.get("lines", []):
            value = " ".join(span.get("text", "") for span in line.get("spans", [])).strip()
            if value:
                result.append({"text": value, "bbox": line["bbox"]})
    return result


def ocr_region_text(page: pymupdf.Page, clip: pymupdf.Rect, tessdata: str) -> str:
    """Run higher-resolution OCR over a small card region in memory."""
    pixmap = page.get_pixmap(clip=clip, dpi=600, alpha=False)
    temporary_pdf = pymupdf.open()
    try:
        region_page = temporary_pdf.new_page(width=clip.width, height=clip.height)
        region_page.insert_image(region_page.rect, stream=pixmap.tobytes("png"))
        textpage = region_page.get_textpage_ocr(language="eng", dpi=400, full=True, tessdata=tessdata)
        return region_page.get_text("text", textpage=textpage)
    finally:
        temporary_pdf.close()


def ocr_region_text_tesseract(
    page: pymupdf.Page,
    clip: pymupdf.Rect,
    tessdata: str,
    page_segmentation_mode: int,
) -> str:
    """OCR a field crop with local Tesseract Sauvola thresholding in memory."""
    executable = shutil.which("tesseract")
    if not executable:
        return ocr_region_text(page, clip, tessdata)
    pixmap = page.get_pixmap(clip=clip, dpi=450, alpha=False)
    try:
        result = subprocess.run(
            [
                executable,
                "stdin",
                "stdout",
                "-l",
                "eng",
                "--psm",
                str(page_segmentation_mode),
                "--tessdata-dir",
                tessdata,
                "-c",
                "thresholding_method=1",
            ],
            input=pixmap.tobytes("png"),
            capture_output=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ocr_region_text(page, clip, tessdata)
    if result.returncode != 0:
        return ocr_region_text(page, clip, tessdata)
    return result.stdout.decode("utf-8", errors="replace")


def extract_unlabeled_date_from_regions(region_texts: list[str]) -> str | None:
    """Read one valid DOB candidate from a targeted DOB crop, repairing OCR O/I errors."""
    dates: set[str] = set()
    digit_confusions = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "|": "1"})
    for text in region_texts:
        normalized_text = text.translate(digit_confusions)
        for match in DATE_PATTERN.finditer(normalized_text):
            normalized_date = normalize_date(match.group(0))
            if normalized_date:
                dates.add(normalized_date)
    return dates.pop() if len(dates) == 1 else None


def extract_holder_name_from_layout(page: pymupdf.Page, textpage: pymupdf.TextPage | None) -> str | None:
    """Find the name row beneath a standalone Name label and before secondary fields."""
    words = page.get_text("words", textpage=textpage) if textpage else page.get_text("words")
    field_words = []
    name_labels = []
    for word in words:
        x0, y0, x1, y1, value, block, line, _word_number, *_ = word
        token = re.sub(r"[^a-z]", "", value.lower())
        if token in {"father", "fathers", "mother", "mothers", "spouse", "spouses", "date", "dob", "birth", "incorporation"}:
            field_words.append((y0, y1, token.rstrip("s") if token.endswith("s") else token))
        if token == "name":
            name_labels.append((x0, y0, x1, y1, block, line))

    candidates: set[str] = set()
    excluded = {"name", "father", "mother", "spouse", "date", "birth", "dob", "pan", "permanent", "account", "number", "card"}
    for label_x0, label_y0, label_x1, label_y1, label_block, label_line in name_labels:
        father_band = any(
            min(label_y1, field_y1) - max(label_y0, field_y0) > min(label_y1 - label_y0, field_y1 - field_y0) * 0.35
            for field_y0, field_y1, field_name in field_words
            if field_name in {"father", "mother", "spouse"}
        )
        if father_band:
            continue

        following_fields = [field_y0 for field_y0, _field_y1, _field_name in field_words if field_y0 > label_y0 + 1]
        lower_bound = min(following_fields) if following_fields else page.rect.height * 0.88
        groups: dict[tuple[int, int], list[tuple[float, float, float, float, str]]] = {}
        for word in words:
            x0, y0, x1, y1, value, block, line, _word_number, *_ = word
            if not re.fullmatch(r"[A-Za-z][A-Za-z'.-]{1,}", value) or value.lower() in excluded:
                continue
            if x0 > page.rect.width * 0.72 or y0 < label_y0 - 1 or y0 >= lower_bound:
                continue
            if DATE_PATTERN.search(value) or PAN_PATTERN.search(value.upper()):
                continue
            groups.setdefault((block, line), []).append((x0, y0, x1, y1, value))

        ranked: list[tuple[float, str]] = []
        for (block, line), group in groups.items():
            # If the value shares a line with its label, only take words to its right.
            if (block, line) == (label_block, label_line):
                group = [word for word in group if word[0] > label_x1]
            if len(group) < 2:
                continue
            center_y = sum((word[1] + word[3]) / 2 for word in group) / len(group)
            if center_y <= (label_y0 + label_y1) / 2 or center_y >= lower_bound:
                continue
            candidate = re.sub(r"\s+", " ", " ".join(word[4] for word in sorted(group, key=lambda item: item[0]))).upper()
            if len(re.findall(r"[A-Z]+", candidate)) >= 2:
                ranked.append((center_y, candidate))
        if ranked:
            candidates.add(min(ranked, key=lambda item: item[0])[1])

    return next(iter(candidates)) if len(candidates) == 1 else None


def validate_pan_rules(pan_number: str, holder_name: str | None) -> dict[str, str]:
    """Apply local structural rules; these do not establish authenticity."""
    checks = {
        "pan_shape": "pass" if re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", pan_number) else "fail",
        "holder_type_code": "pass" if len(pan_number) == 10 and pan_number[3] in VALID_HOLDER_TYPES else "fail",
        "serial_range": "not_checked",
        "name_initial": "not_checked",
    }
    if checks["pan_shape"] == "pass":
        serial_number = int(pan_number[5:9])
        checks["serial_range"] = "pass" if 1 <= serial_number <= 9999 else "fail"

    if holder_name and checks["pan_shape"] == "pass":
        name_parts = re.findall(r"[A-Z]+", holder_name.upper())
        if pan_number[3] == "P":
            if len(name_parts) >= 2:
                checks["name_initial"] = "pass" if name_parts[-1][0] == pan_number[4] else "mismatch"
        elif name_parts:
            checks["name_initial"] = "pass" if name_parts[0][0] == pan_number[4] else "mismatch"
    return checks


def normalize_name(value: str) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", value.upper()).strip()


def choose_holder_name(
    primary: str | None,
    focused: list[str] | str | None,
    pan_number: str | None,
    layout_anchored: str | None = None,
) -> tuple[str | None, bool]:
    """Choose a name supported by the PAN initial rule; abstain on ambiguity."""
    focused_candidates = focused if isinstance(focused, list) else [focused] if focused else []
    candidates = [candidate for candidate in [layout_anchored, *focused_candidates, primary] if candidate]
    unique_candidates: dict[str, str] = {}
    for candidate in candidates:
        unique_candidates.setdefault(normalize_name(candidate), candidate)
    candidates = list(unique_candidates.values())
    if not candidates:
        return None, False

    if pan_number:
        matching = [
            candidate for candidate in candidates
            if validate_pan_rules(pan_number, candidate)["name_initial"] == "pass"
        ]
        matching_by_value = {normalize_name(candidate): candidate for candidate in matching}
        if len(matching_by_value) == 1:
            return next(iter(matching_by_value.values())), False
        if len(matching_by_value) > 1:
            return None, True
        return None, True

    if len(candidates) == 1:
        return candidates[0], False
    return None, True


def build_ocr_diagnostics(
    text: str,
    lines: list[str],
    candidates: list[str],
    layout_lines: list[dict[str, object]] | None = None,
    page_rect: pymupdf.Rect | None = None,
) -> dict[str, int | bool]:
    """Return only safe processing signals; never include OCR text or field values."""
    name_label_found = False
    name_value_near_label = False
    date_label_found = False
    date_value_near_label = False
    date_shaped_value_found = any(DATE_PATTERN.search(line) for line in lines)
    date_fallback_location_found = False

    for index, line in enumerate(lines):
        holder_section = re.split(r"\b(?:father(?:['’]s)?|mother(?:['’]s)?|spouse(?:['’]s)?)\s+name\b", line, maxsplit=1, flags=re.IGNORECASE)[0]
        if NAME_LABEL.search(holder_section):
            name_label_found = True
            nearby = [holder_section, *lines[index + 1:index + 3]]
            name_value_near_label = name_value_near_label or any(
                len(re.findall(r"[A-Za-z]{2,}", value)) >= 2
                and not DATE_LABEL.search(value)
                and not DATE_PATTERN.search(value)
                and not PAN_PATTERN.search(value.upper())
                for value in nearby
            )
        if DATE_LABEL.search(line):
            date_label_found = True
            date_value_near_label = date_value_near_label or any(
                DATE_PATTERN.search(value) is not None for value in lines[index:index + 3]
            )

    if layout_lines and page_rect:
        date_fallback_location_found = any(
            item["bbox"][0] <= page_rect.width * 0.38
            and item["bbox"][1] >= page_rect.height * 0.72
            and DATE_PATTERN.search(str(item["text"]))
            for item in layout_lines
        )

    return {
        "recognized_line_count": len(lines),
        "pan_candidate_count": len(candidates),
        "name_label_found": name_label_found,
        "name_value_near_label": name_value_near_label,
        "date_label_found": date_label_found,
        "date_value_near_label": date_value_near_label,
        "date_shaped_value_found_anywhere": date_shaped_value_found,
        "date_fallback_location_found": date_fallback_location_found,
    }


