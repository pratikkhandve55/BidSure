"""GST registration certificate extraction and synthetic verification."""

import re
from datetime import datetime
from difflib import SequenceMatcher

import pymupdf
from fastapi import HTTPException

from .pan_extraction import find_english_tessdata, ocr_region_text_tesseract
from .verification_gateway import gst_verification_adapter


EXTRACTOR_VERSION = "gst-extractor-11"
MAX_GST_PDF_BYTES = 5 * 1024 * 1024
GSTIN_CANDIDATE = re.compile(
    r"(?<![A-Z0-9])[0-9OQDILZSBG](?:[ \t]*[A-Z0-9]){14}(?![A-Z0-9])",
    re.I,
)
GSTIN_SHAPE = re.compile(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]{3}")
PAN_SHAPE = re.compile(r"[A-Z]{5}[0-9]{4}[A-Z]")
GSTIN_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
OCR_TO_DIGIT = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "G": "6", "B": "8"}
OCR_TO_LETTER = {"0": "O", "1": "I", "2": "Z", "5": "S", "6": "G", "8": "B"}
OCR_CONFUSION_GROUPS = ("0OQD", "1IL", "2Z", "5S", "6G", "8B", "IJ")
LEGAL_NAME_LABEL = re.compile(r"\b(?:legal\s+name(?:\s+of\s+(?:the\s+)?business)?|name\s+of\s+business)\b", re.I)
TRADE_NAME_LABEL = re.compile(r"\btrade\s+name\b", re.I)
DATE_LABEL = re.compile(r"\b(?:date\s+of\s+liability|effective\s+date\s+of\s+registration|date\s+of\s+registration|registration\s+date)\b", re.I)
CONSTITUTION_LABEL = re.compile(r"\bconstitution\s+of\s+business\b", re.I)
ADDRESS_LABEL = re.compile(
    r"\b(?:address\s+of\s+principal(?:\s+place(?:\s+of\s+business)?)?|"
    r"principal\s+place(?:\s+of\s+business)?|place\s+of\s+business)\b",
    re.I,
)
REGISTRATION_TYPE_LABEL = re.compile(r"\btype\s+of\s+registration\b", re.I)
VALIDITY_LABEL = re.compile(r"\bperiod\s+of\s+validity\b", re.I)
APPROVING_AUTHORITY_LABEL = re.compile(r"\b(?:particulars\s+of\s+approving\s+authority|approving\s+authority)\b", re.I)
ISSUE_DATE_LABEL = re.compile(r"\bdate\s+of\s+issue\s+of\s+certificate\b", re.I)
DATE_VALUE_PATTERN = re.compile(r"(?<!\d)(?:\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}[./-]\d{1,2}[./-]\d{1,2})(?!\d)")
GST_FIELD_LABELS = (
    LEGAL_NAME_LABEL, TRADE_NAME_LABEL, CONSTITUTION_LABEL, ADDRESS_LABEL,
    DATE_LABEL, VALIDITY_LABEL, REGISTRATION_TYPE_LABEL,
    APPROVING_AUTHORITY_LABEL, ISSUE_DATE_LABEL,
)
LABEL_ALIASES = {
    LEGAL_NAME_LABEL: ("legal name", "legal name of business", "name of business"),
    TRADE_NAME_LABEL: ("trade name",),
    DATE_LABEL: ("date of liability", "effective date of registration", "date of registration"),
    CONSTITUTION_LABEL: ("constitution of business",),
    ADDRESS_LABEL: (
        "address of principal place of business", "address of principal",
        "principal place of business", "principal place of business address", "place of business",
    ),
    REGISTRATION_TYPE_LABEL: ("type of registration",),
    VALIDITY_LABEL: ("period of validity",),
    APPROVING_AUTHORITY_LABEL: ("particulars of approving authority", "approving authority"),
    ISSUE_DATE_LABEL: ("date of issue of certificate",),
}
ADDRESS_COMPONENTS = (
    ("Building/flat", re.compile(r"\bbuilding\s*(?:no\.?|number)\s*/\s*flat\s*(?:no\.?)?\s*:?", re.I), 2),
    ("Premises", re.compile(r"\bname\s+of\s+premises\s*/\s*building\s*:?", re.I), 4),
    ("Road/street", re.compile(r"\broad\s*/\s*street\s*:?", re.I), 4),
    ("Nearby landmark", re.compile(r"\bnearby\s+landmark\s*:?", re.I), 4),
    ("Locality", re.compile(r"\blocality\s*/\s*sub\s*locality\s*:?", re.I), 4),
    ("City/town", re.compile(r"\bcity\s*/\s*town\s*/\s*village\s*:?", re.I), 1),
    ("District", re.compile(r"\bdistrict\s*:?", re.I), 2),
    ("State", re.compile(r"\bstate\s*:?", re.I), 2),
    ("PIN", re.compile(r"\bpin\s*code\s*:?", re.I), 1),
)


def _find_label_span(line: str, pattern: re.Pattern[str]) -> tuple[int, int] | None:
    direct = pattern.search(line)
    if direct:
        return direct.span()

    words = list(re.finditer(r"[A-Za-z0-9]+", line))
    best: tuple[float, int, int] | None = None
    for alias in LABEL_ALIASES.get(pattern, ()):
        expected = re.sub(r"[^A-Z0-9]", "", alias.upper())
        expected_word_count = len(alias.split())
        for start in range(len(words)):
            max_count = min(len(words) - start, expected_word_count + 1)
            for count in range(max(1, expected_word_count - 1), max_count + 1):
                actual = "".join(word.group(0).upper() for word in words[start:start + count])
                score = SequenceMatcher(None, expected, actual).ratio()
                threshold = 0.84 if expected_word_count <= 2 else 0.82
                if score >= threshold and (best is None or score > best[0]):
                    best = (score, words[start].start(), words[start + count - 1].end())
    return (best[1], best[2]) if best else None


def _has_any_gst_label(line: str, excluded: re.Pattern[str] | None = None) -> bool:
    return any(label is not excluded and _find_label_span(line, label) for label in GST_FIELD_LABELS)


def _label_value(lines: list[str], pattern: re.Pattern[str]) -> str | None:
    for index, line in enumerate(lines):
        span = _find_label_span(line, pattern)
        if not span:
            continue
        tail = line[span[1]:].strip(" :-|\t")
        tail = re.sub(r"^(?:,\s*)?if\s+any\b", "", tail, flags=re.I).strip(" :-|\t")
        tail = re.sub(r"^of(?:\s+business)?\b[|:\s]*", "", tail, flags=re.I)
        other_label_spans = [
            candidate_span[0]
            for other_label in GST_FIELD_LABELS
            if other_label is not pattern
            if (candidate_span := _find_label_span(tail, other_label))
        ]
        if other_label_spans:
            tail = tail[:min(other_label_spans)].strip(" :-|\t")
        if tail and len(tail) > 1:
            return re.sub(r"\s+", " ", tail).strip()
        for candidate in lines[index + 1:index + 8]:
            value = candidate.strip(" :-|\t")
            if re.fullmatch(r"\d{1,2}\.?", value):
                continue
            if _has_any_gst_label(value):
                break
            if value:
                return re.sub(r"\s+", " ", value).strip()
    return None


def _extract_labeled_date(lines: list[str], pattern: re.Pattern[str]) -> str | None:
    stop_labels = tuple(label for label in GST_FIELD_LABELS if label is not pattern)
    for index, line in enumerate(lines):
        if not _find_label_span(line, pattern):
            continue
        for candidate in lines[index:index + 7]:
            if candidate != line and any(_find_label_span(candidate, label) for label in stop_labels):
                break
            match = DATE_VALUE_PATTERN.search(candidate)
            if match and _normalize_date(match.group(0)):
                return match.group(0)
    return None


def _extract_address_components(lines: list[str]) -> list[str]:
    extracted: list[str] = []
    for label, pattern, word_limit in ADDRESS_COMPONENTS:
        values: set[str] = set()
        for line in lines:
            match = pattern.search(line)
            if not match:
                continue
            tail = line[match.end():]
            tail = re.split(r"[|_=~]+|[“”‘’]+", tail, maxsplit=1)[0]
            tail = re.sub(r"^[^A-Za-z0-9]+", "", tail)
            words = re.findall(r"[A-Za-z0-9][A-Za-z0-9.'#/-]*", tail)
            words = [word.strip(".'#/-") for word in words if word.strip(".'#/-")]
            if label == "Building/flat":
                building_number = re.match(r"\d+[A-Za-z]?(?:[-/]\w+)?", " ".join(words))
                if building_number:
                    values.add(building_number.group(0))
                continue
            value = " ".join(words[:word_limit]).strip()
            if value:
                values.add(value)
        if values:
            best_value = max(values, key=lambda value: (sum(char.isalnum() for char in value) / len(value), len(value)))
            extracted.append(f"{label}: {best_value}")
    return extracted


def _extract_principal_address(lines: list[str]) -> str | None:
    structured_address = _extract_address_components(lines)
    if len(structured_address) >= 3:
        return "; ".join(structured_address)
    for index, line in enumerate(lines):
        span = _find_label_span(line, ADDRESS_LABEL)
        if not span:
            continue
        chunks: list[str] = []
        tail = line[span[1]:].strip(" :-|\t")
        tail = re.sub(r"^of(?:\s+business)?\b[|:\s]*", "", tail, flags=re.I)
        if tail:
            chunks.append(tail)
        address_lines = [line]
        for candidate in lines[index + 1:index + 80]:
            if _has_any_gst_label(candidate, ADDRESS_LABEL):
                break
            value = candidate.strip(" :-|\t")
            if re.fullmatch(r"\d{1,2}\.?", value):
                continue
            if value:
                chunks.append(value)
                address_lines.append(candidate)
        structured_address = _extract_address_components(address_lines)
        if len(structured_address) >= 3:
            return "; ".join(structured_address)
        if chunks:
            raw_address = re.sub(r"\s+", " ", " ".join(chunks)).strip()
            alphanumeric_ratio = sum(character.isalnum() for character in raw_address) / max(len(raw_address), 1)
            if len(raw_address) > 240 or alphanumeric_ratio < 0.72 or re.search(r"[_|=~]{2,}", raw_address):
                return None
            return raw_address
    return None


def _normalize_constitution(value: str | None) -> tuple[str | None, str]:
    if not value:
        return None, "not_checked"
    allowed = (
        "Proprietorship", "Partnership", "Private Limited Company", "Public Limited Company",
        "Limited Liability Partnership", "Government Department", "Trust", "Society", "HUF",
    )
    cleaned = re.sub(r"[^A-Z0-9]+", "", value.upper())
    ranked = sorted(
        ((SequenceMatcher(None, cleaned, re.sub(r"[^A-Z0-9]+", "", option.upper())).ratio(), option) for option in allowed),
        reverse=True,
    )
    if ranked[0][0] >= 0.78 and (len(ranked) == 1 or ranked[0][0] - ranked[1][0] >= 0.06):
        return ranked[0][1], "applied" if ranked[0][1] != value else "not_needed"
    return value, "unresolved"


def _is_constitution_value(value: str | None) -> bool:
    if not value:
        return False
    normalized, correction = _normalize_constitution(value)
    return correction in {"applied", "not_needed"} and normalized is not None


def _gstin_expected_check(prefix: str) -> str:
    total = 0
    factor = 2
    for character in reversed(prefix):
        product = GSTIN_ALPHABET.index(character) * factor
        total += product // 36 + product % 36
        factor = 1 if factor == 2 else 2
    return GSTIN_ALPHABET[(36 - total % 36) % 36]


def _gstin_checksum_is_valid(gstin: str) -> bool:
    return gstin[-1] == _gstin_expected_check(gstin[:14])


def _normalize_gstin_ocr_candidate(raw_candidate: str) -> tuple[str, str]:
    """Repair only position-specific OCR confusions, then check the GSTIN checksum."""
    raw = re.sub(r"\s+", "", raw_candidate.upper())
    if len(raw) != 15:
        return raw, "unresolved"

    chars = list(raw)
    for index in (0, 1, 7, 8, 9, 10, 12):
        chars[index] = OCR_TO_DIGIT.get(chars[index], chars[index])
    for index in (2, 3, 4, 5, 6, 11):
        chars[index] = OCR_TO_LETTER.get(chars[index], chars[index])

    prefix = "".join(chars[:14])
    if not re.fullmatch(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]{2}", prefix):
        return "".join(chars), "unresolved"

    prefix_candidates = {prefix}
    for index in (2, 3, 4, 5, 6):
        if prefix[index] == "I":
            alternate = list(prefix)
            alternate[index] = "J"
            prefix_candidates.add("".join(alternate))
        elif prefix[index] == "J":
            alternate = list(prefix)
            alternate[index] = "I"
            prefix_candidates.add("".join(alternate))

    observed_check = raw[-1]
    valid_candidates: set[str] = set()
    for prefix_candidate in prefix_candidates:
        expected_check = _gstin_expected_check(prefix_candidate)
        equivalent_ocr_character = any(
            observed_check in group and expected_check in group
            for group in OCR_CONFUSION_GROUPS
        )
        if observed_check == expected_check or equivalent_ocr_character:
            valid_candidates.add(prefix_candidate + expected_check)
    if len(valid_candidates) == 1:
        corrected = next(iter(valid_candidates))
        return corrected, "applied" if corrected != raw else "not_needed"
    return prefix + observed_check, "unresolved"


def _resolve_gstin_candidates(candidates: list[str]) -> tuple[str | None, list[str], str]:
    checksum_valid_candidates: set[str] = set()
    corrections: set[str] = set()
    for candidate in candidates:
        normalized, correction = _normalize_gstin_ocr_candidate(candidate)
        if GSTIN_SHAPE.fullmatch(normalized) and _gstin_checksum_is_valid(normalized):
            checksum_valid_candidates.add(normalized)
            corrections.add(correction)
    if len(checksum_valid_candidates) == 1:
        only_candidate = next(iter(checksum_valid_candidates))
        correction = "applied" if "applied" in corrections else "not_needed"
        return only_candidate, candidates, correction
    if len(checksum_valid_candidates) > 1:
        return None, candidates, "unresolved"
    if len(candidates) != 1:
        return None, candidates, "unresolved" if candidates else "not_needed"
    normalized, corrected = _normalize_gstin_ocr_candidate(candidates[0])
    return normalized, candidates, corrected


def _extract_gstin(text: str, focused_registration_text: str = "") -> tuple[str | None, list[str], str]:
    if focused_registration_text.strip():
        focused_candidates = sorted({
            re.sub(r"\s+", "", value)
            for value in GSTIN_CANDIDATE.findall(focused_registration_text.upper())
        })
        focused_result = _resolve_gstin_candidates(focused_candidates)
        focused_gstin = focused_result[0]
        if focused_gstin and GSTIN_SHAPE.fullmatch(focused_gstin) and _gstin_checksum_is_valid(focused_gstin):
            return focused_result

    candidates = sorted({re.sub(r"\s+", "", value) for value in GSTIN_CANDIDATE.findall(text.upper())})
    return _resolve_gstin_candidates(candidates)


def _normalize_name(value: str | None) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", (value or "").upper()).strip()


def _normalize_date(value: str | None) -> str | None:
    if not value:
        return None
    for date_format in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(value.strip(), date_format).date().isoformat()
        except ValueError:
            continue
    return None


def _supplemental_gstin_ocr(page: pymupdf.Page, tessdata: str) -> str:
    """Read only the registration-number band to resolve noisy full-page candidates."""
    clip = pymupdf.Rect(
        page.rect.width * 0.05,
        page.rect.height * 0.20,
        page.rect.width * 0.88,
        page.rect.height * 0.30,
    )
    snippets: list[str] = []
    for mode in (6, 11):
        try:
            recognized = ocr_region_text_tesseract(page, clip, tessdata, page_segmentation_mode=mode)
        except Exception:
            continue
        if recognized.strip():
            snippets.append(recognized)
    return "\n".join(snippets)


def _supplemental_gst_table_ocr(page: pymupdf.Page, tessdata: str) -> str:
    """Recover low-contrast identity and address/date rows in the GST REG-06 table."""
    bounds = (
        (0.07, 0.27, 0.94, 0.77),
        (0.07, 0.38, 0.94, 0.44),
    )
    snippets: list[str] = []
    for index, (x0, y0, x1, y1) in enumerate(bounds):
        clip = pymupdf.Rect(
            page.rect.width * x0,
            page.rect.height * y0,
            page.rect.width * x1,
            page.rect.height * y1,
        )
        modes = (6, 11) if index == 0 else (6,)
        for mode in modes:
            try:
                recognized = ocr_region_text_tesseract(page, clip, tessdata, page_segmentation_mode=mode)
            except Exception:
                continue
            if recognized.strip():
                snippets.append(recognized)
    return "\n".join(snippets)


def process_gst_pdf(contents: bytes, *, compare_registry: bool = True) -> dict[str, object]:
    page_texts: list[str] = []
    ocr_used = False
    focused_gstin_text = ""
    try:
        with pymupdf.open(stream=contents, filetype="pdf") as pdf:
            if pdf.page_count < 1 or pdf.page_count > 5:
                raise HTTPException(status_code=422, detail="Upload a GST registration PDF containing between 1 and 5 pages.")
            for page_number, page in enumerate(pdf):
                text = page.get_text("text")
                if not text.strip():
                    tessdata = find_english_tessdata()
                    if not tessdata:
                        raise HTTPException(
                            status_code=503,
                            detail="Local OCR could not load English data. Check Tesseract's eng.traineddata and restart the backend.",
                        )
                    try:
                        text_page = page.get_textpage_ocr(language="eng", dpi=300, full=True, tessdata=tessdata)
                        text = page.get_text("text", textpage=text_page)
                        ocr_used = True
                    except Exception as exc:
                        raise HTTPException(status_code=503, detail="Local OCR could not process this GST PDF.") from exc
                if page_number == 0 and ocr_used:
                    tessdata = find_english_tessdata()
                    if tessdata:
                        focused_gstin_text = _supplemental_gstin_ocr(page, tessdata)
                        supplemental_text = _supplemental_gst_table_ocr(page, tessdata)
                        if supplemental_text:
                            text = supplemental_text + "\n" + text
                page_texts.append(text)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=422, detail="The GST PDF could not be opened or read.") from exc

    text = "\n".join(page_texts)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    gstin, candidates, gstin_ocr_correction = _extract_gstin(text, focused_gstin_text)
    legal_name_candidate = _label_value(lines, LEGAL_NAME_LABEL)
    legal_name_rejected = _is_constitution_value(legal_name_candidate)
    legal_name = None if legal_name_rejected else legal_name_candidate
    trade_name = _label_value(lines, TRADE_NAME_LABEL)
    date_of_liability = _extract_labeled_date(lines, DATE_LABEL)
    normalized_liability_date = _normalize_date(date_of_liability)
    constitution, constitution_ocr_correction = _normalize_constitution(_label_value(lines, CONSTITUTION_LABEL))
    principal_address = _extract_principal_address(lines)
    registration_type = _label_value(lines, REGISTRATION_TYPE_LABEL)
    validity_period = _label_value(lines, VALIDITY_LABEL)
    if validity_period and validity_period.strip().casefold() in {"~", "-", "—", "na", "n/a"}:
        validity_period = None
    approving_authority = _label_value(lines, APPROVING_AUTHORITY_LABEL)
    issue_date = _extract_labeled_date(lines, ISSUE_DATE_LABEL)

    result: dict[str, object] = {
        "document_type": "GST Registration",
        "status": "needs_resubmission",
        "ocr_used": ocr_used,
        "extractor_version": EXTRACTOR_VERSION,
        "fields": {
            "gstin": gstin,
            "legal_name": legal_name,
            "trade_name": trade_name,
            "constitution_of_business": constitution,
            "principal_place_of_business": principal_address,
            "date_of_liability": date_of_liability,
            "period_of_validity": validity_period,
            "registration_type": registration_type,
            "approving_authority": approving_authority,
            "certificate_issue_date": issue_date,
        },
        "message": "",
        "checks": {
            "gstin_candidate": "pass" if gstin else ("multiple_candidates" if len(candidates) > 1 else "not_found"),
            "gstin_structure": "not_checked",
            "gstin_checksum": "not_checked",
            "gstin_ocr_correction": gstin_ocr_correction,
            "embedded_pan_structure": "not_checked",
            "synthetic_registry": "not_checked",
            "legal_name_match": "not_checked",
            "state_code_match": "not_checked",
            "date_of_liability_match": "not_checked",
            "registration_status": "not_checked",
            "constitution_ocr_correction": constitution_ocr_correction,
        },
        "verification_source": gst_verification_adapter.source,
        "ocr_diagnostics": {
            "recognized_line_count": len(lines),
            "legal_name_label_found": any(_find_label_span(line, LEGAL_NAME_LABEL) for line in lines),
            "legal_name_value_found": bool(legal_name),
            "legal_name_candidate_rejected": legal_name_rejected,
            "trade_name_label_found": any(_find_label_span(line, TRADE_NAME_LABEL) for line in lines),
            "date_liability_label_found": any(_find_label_span(line, DATE_LABEL) for line in lines),
            "date_liability_value_found": bool(date_of_liability),
            "constitution_label_found": any(_find_label_span(line, CONSTITUTION_LABEL) for line in lines),
            "address_label_found": any(_find_label_span(line, ADDRESS_LABEL) for line in lines),
            "address_value_found": bool(principal_address),
        },
    }

    if not gstin:
        result["message"] = "OCR did not find one unique GSTIN. Upload a clearer GST registration PDF."
        return result
    if not GSTIN_SHAPE.fullmatch(gstin):
        result["status"] = "needs_resubmission" if ocr_used else "format_failed"
        result["checks"]["gstin_structure"] = "fail"
        result["message"] = "OCR could not read a GSTIN with the expected 15-character structure. Rescan the certificate for review." if ocr_used else "The extracted GSTIN does not match the expected 15-character structure."
        return result

    result["checks"]["gstin_structure"] = "pass"
    result["checks"]["gstin_checksum"] = "pass" if _gstin_checksum_is_valid(gstin) else "fail"
    if result["checks"]["gstin_checksum"] == "fail":
        result["status"] = "needs_resubmission" if ocr_used else "format_failed"
        result["message"] = "The OCR GSTIN candidate failed its check digit. This may be an OCR misread; upload a clearer scan for review." if ocr_used else "The extracted GSTIN check digit does not agree with its first 14 characters. Verify the source value."
        return result

    embedded_pan = gstin[2:12]
    result["checks"]["embedded_pan_structure"] = "pass" if PAN_SHAPE.fullmatch(embedded_pan) else "fail"
    if result["checks"]["embedded_pan_structure"] == "fail":
        result["status"] = "needs_resubmission" if ocr_used else "format_failed"
        result["message"] = "The PAN segment embedded in the OCR GSTIN candidate could not be read clearly." if ocr_used else "The PAN segment embedded in the GSTIN does not match PAN structure."
        return result

    if not compare_registry:
        result["status"] = "manual_review"
        result["checks"]["synthetic_registry"] = "not_checked"
        result["message"] = "GSTIN structure passed. Trusted-record comparison is pending."
        return result

    record = gst_verification_adapter.lookup_gstin(gstin)
    if record is None:
        result["status"] = "record_not_found"
        result["checks"]["synthetic_registry"] = "no_record"
        result["message"] = "The GSTIN was not found in the local synthetic registry. This is not an official GST lookup."
        return result

    result["checks"]["synthetic_registry"] = "record_found"
    if not legal_name:
        result["status"] = "needs_resubmission"
        result["checks"]["legal_name_match"] = "not_checked"
        result["message"] = "A synthetic GST record was found, but the certificate legal name was not clearly extracted."
        return result
    if not normalized_liability_date:
        result["status"] = "needs_resubmission"
        result["message"] = "A synthetic GST record was found, but the certificate date of liability was missing or unreadable."
        return result

    name_matches = _normalize_name(legal_name) == _normalize_name(record["legal_name"])
    result["checks"]["legal_name_match"] = "match" if name_matches else "mismatch"
    state_matches = gstin[:2] == record["state_code"]
    result["checks"]["state_code_match"] = "match" if state_matches else "mismatch"
    liability_date_matches = normalized_liability_date == record["registration_date"]
    result["checks"]["date_of_liability_match"] = "match" if liability_date_matches else "mismatch"
    active = str(record["status"]).casefold() == "active"
    result["checks"]["registration_status"] = "active" if active else "inactive"
    if name_matches and state_matches and active and liability_date_matches:
        result["status"] = "database_match"
        result["message"] = "GSTIN structure and legal name match the local synthetic test record. This is not an official GST verification."
    else:
        result["status"] = "database_mismatch"
        result["message"] = "The extracted legal name or synthetic registration status does not match the local test record."
    return result
