"""PAN extraction, deterministic rules, and verification orchestration."""

import pymupdf
from fastapi import HTTPException

from .pan_extraction import (
    EXTRACTOR_VERSION,
    PAN_PATTERN,
    build_ocr_diagnostics,
    choose_holder_name,
    extract_card_date,
    extract_unlabeled_date_from_regions,
    extract_holder_name,
    extract_holder_name_from_layout,
    find_english_tessdata,
    get_layout_lines,
    normalize_name,
    ocr_region_text_tesseract,
    validate_pan_rules,
)
from .verification_gateway import pan_verification_adapter


def process_pan_pdf(contents: bytes, *, compare_registry: bool = True) -> dict[str, object]:
    ocr_used = False
    targeted_name_ocr_used = False
    targeted_date_ocr_used = False
    focused_name_texts: list[str] = []
    focused_date_texts: list[str] = []
    layout_anchored_name: str | None = None
    layout_lines: list[dict[str, object]] = []
    page_rect: pymupdf.Rect | None = None
    ocr_text_page: pymupdf.TextPage | None = None
    try:
        with pymupdf.open(stream=contents, filetype="pdf") as pdf:
            if pdf.page_count != 1:
                raise HTTPException(status_code=422, detail="Upload a one-page PDF containing the front of the PAN card.")
            page = pdf[0]
            extracted_text = page.get_text("text")
            if not extracted_text.strip():
                try:
                    # OCR reads text rendered as pixels. A higher DPI helps with
                    # small PAN text, at the cost of a slower request.
                    tessdata = find_english_tessdata()
                    if not tessdata:
                        raise FileNotFoundError("eng.traineddata was not found")
                    ocr_text_page = page.get_textpage_ocr(
                        language="eng",
                        dpi=300,
                        full=True,
                        tessdata=tessdata,
                    )
                    extracted_text = page.get_text("text", textpage=ocr_text_page)
                    ocr_used = True
                except Exception as exc:
                    raise HTTPException(
                        status_code=503,
                        detail="Local OCR could not load English data. Check that Tesseract's eng.traineddata is installed and restart the backend.",
                    ) from exc
            layout_lines = get_layout_lines(page, ocr_text_page)
            page_rect = page.rect
            layout_anchored_name = extract_holder_name_from_layout(page, ocr_text_page)
            primary_name_lines = [line.strip() for line in extracted_text.splitlines() if line.strip()]
            # For scanned PDFs, make targeted passes over likely name rows in
            # common card layouts. Sauvola binarization can recover faint text.
            if ocr_used or not extract_holder_name(primary_name_lines):
                tessdata = find_english_tessdata()
                if tessdata:
                    name_regions = (
                        (0.05, 0.53, 0.46, 0.69),
                        (0.01, 0.50, 0.42, 0.70),
                    )
                    for x0, y0, x1, y1 in name_regions:
                        name_clip = pymupdf.Rect(
                            page.rect.width * x0,
                            page.rect.height * y0,
                            page.rect.width * x1,
                            page.rect.height * y1,
                        )
                        for psm in (6, 11):
                            try:
                                focused_text = ocr_region_text_tesseract(page, name_clip, tessdata, psm)
                                if focused_text.strip():
                                    focused_name_texts.append(focused_text)
                                    targeted_name_ocr_used = True
                            except Exception:
                                continue
                    if ocr_used and not extract_card_date(primary_name_lines, layout_lines, page_rect):
                        date_clip = pymupdf.Rect(
                            page.rect.width * 0.04,
                            page.rect.height * 0.70,
                            page.rect.width * 0.44,
                            page.rect.height * 0.95,
                        )
                        for psm in (6, 11):
                            try:
                                date_text = ocr_region_text_tesseract(page, date_clip, tessdata, psm)
                                if date_text.strip():
                                    focused_date_texts.append(date_text)
                                    targeted_date_ocr_used = True
                            except Exception:
                                continue
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=422, detail="The PDF could not be opened or read.") from exc

    primary_lines = [line.strip() for line in extracted_text.splitlines() if line.strip()]
    focused_lines = [
        line.strip()
        for text in focused_name_texts
        for line in text.splitlines()
        if line.strip()
    ]
    date_region_lines = [
        line.strip()
        for text in focused_date_texts
        for line in text.splitlines()
        if line.strip()
    ]
    lines = [*primary_lines, *focused_lines, *date_region_lines]
    diagnostic_text = "\n".join([extracted_text, *focused_name_texts, *focused_date_texts])
    normalized_text = " ".join(" ".join([extracted_text, *focused_name_texts]).upper().split())
    candidates = sorted({"".join(candidate.split()) for candidate in PAN_PATTERN.findall(normalized_text)})
    diagnostics = build_ocr_diagnostics(diagnostic_text, lines, candidates, layout_lines, page_rect)
    pan_number = candidates[0] if len(candidates) == 1 else None
    primary_name = extract_holder_name(primary_lines)
    focused_names = [
        name
        for name in (
            extract_holder_name([line.strip() for line in text.splitlines() if line.strip()])
            for text in focused_name_texts
        )
        if name
    ]
    holder_name, name_ocr_conflict = choose_holder_name(primary_name, focused_names, pan_number, layout_anchored_name)
    card_date = extract_card_date(primary_lines, layout_lines, page_rect)
    if card_date is None:
        card_date = extract_unlabeled_date_from_regions(focused_date_texts)

    if not diagnostic_text.strip():
        return {
            "document_type": "PAN",
            "status": "ocr_no_text",
            "ocr_used": ocr_used,
            "extractor_version": EXTRACTOR_VERSION,
            "targeted_name_ocr_used": targeted_name_ocr_used,
            "targeted_date_ocr_used": targeted_date_ocr_used,
            "name_ocr_conflict": name_ocr_conflict,
            "name_layout_anchor_found": layout_anchored_name is not None,
            "fields": {"pan_number": None, "holder_name": holder_name, "date_of_birth_or_incorporation": card_date},
            "message": "OCR ran, but no readable text was recognized. Try a clearer scan or resubmit the PDF.",
            "checks": {"pdf": "pass", "ocr": "completed_no_text", "pan_format": "not_checked", "database_match": "not_checked"},
            "ocr_diagnostics": diagnostics,
        }

    checks: dict[str, str] = {
        "pdf": "pass",
        "ocr": "completed" if ocr_used else "not_needed_text_layer_found",
        "pan_shape": "pass" if pan_number else "not_unique_or_not_found",
        "holder_type_code": "not_checked",
        "serial_range": "not_checked",
        "name_initial": "not_checked",
        "mock_registry": "not_checked",
        "holder_name_match": "not_checked",
        "date_match": "not_checked",
    }

    if not pan_number:
        status = "needs_resubmission"
        message = "No single PAN-shaped value could be read. Upload a clearer front-side PDF."
        checks["pan_shape"] = "multiple_candidates" if len(candidates) > 1 else "not_found"
    else:
        rule_checks = validate_pan_rules(pan_number, holder_name)
        checks.update(rule_checks)
        if any(rule_checks[key] == "fail" for key in ("pan_shape", "holder_type_code", "serial_range")):
            status = "format_failed"
            message = "The extracted PAN candidate failed a structural rule. Check the scan and upload a clearer copy if needed."
        elif rule_checks["name_initial"] == "mismatch":
            status = "needs_resubmission"
            message = "OCR produced a holder-name candidate that does not agree with the PAN name-initial rule. Check the scan and resubmit a clearer copy."
        elif name_ocr_conflict:
            status = "needs_resubmission"
            message = "OCR did not produce one clear holder name consistent with the PAN name-initial rule. Upload a clearer scan before name/database verification."
        elif not compare_registry:
            status = "manual_review"
            checks["mock_registry"] = "not_checked"
            message = "PAN structure passed. Trusted-record comparison is pending."
        else:
            record = pan_verification_adapter.lookup_pan(pan_number)
            if record is None:
                status = "record_not_found"
                checks["mock_registry"] = "no_record"
                message = "The PAN candidate was not found in the local synthetic registry. This is not a government registry lookup."
            else:
                checks["mock_registry"] = "record_found"
                if holder_name:
                    checks["holder_name_match"] = "match" if normalize_name(holder_name) == normalize_name(record["holder_name"]) else "mismatch"
                if card_date:
                    checks["date_match"] = "match" if card_date == record["date_of_birth_or_incorporation"] else "mismatch"

                if not holder_name or not card_date:
                    status = "needs_resubmission"
                    message = "A local record was found, but the holder name or date was not clearly extracted. Upload a clearer copy."
                elif checks["holder_name_match"] == "match" and checks["date_match"] == "match":
                    status = "database_match"
                    message = "PAN, holder name, and date match the local synthetic test record. This is not an official verification."
                else:
                    status = "database_mismatch"
                    message = "A local record was found, but the extracted name or date does not match it. Check the OCR result and test record."

    return {
        "document_type": "PAN",
        "status": status,
        "ocr_used": ocr_used,
        "extractor_version": EXTRACTOR_VERSION,
        "targeted_name_ocr_used": targeted_name_ocr_used,
        "targeted_date_ocr_used": targeted_date_ocr_used,
        "name_ocr_conflict": name_ocr_conflict,
        "name_layout_anchor_found": layout_anchored_name is not None,
        "fields": {
            "pan_number": pan_number,
            "holder_name": holder_name,
            "date_of_birth_or_incorporation": card_date,
        },
        "message": message,
        "checks": checks,
        "ocr_diagnostics": diagnostics,
        "verification_source": pan_verification_adapter.source,
    }
