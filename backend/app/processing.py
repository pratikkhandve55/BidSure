import json
import re
import subprocess
import sys
from datetime import datetime
from io import BytesIO
from threading import BoundedSemaphore

import pymupdf
from PIL import Image, ImageOps
from sqlalchemy import select, update
from .db import ROOT, Session, now
from .models import Bid, Document, Job
from .rules import evaluate
from .storage import storage
from .utils import audit, audience, notify

SLOTS = BoundedSemaphore(2)
KEYWORDS = {
    "gst": ["gst registration", "gstin", "goods and services tax"],
    "pan": ["pan declaration", "permanent account number", "pan card"],
    "turnover": ["turnover"],
    "technical": ["technical certificate", "technical capability"],
    "udyam": ["udyam"],
    "startup": ["startup india"],
    "nsic": ["nsic"],
    "epfo": ["epfo"],
    "esic": ["esic"],
    "oem": ["oem authorization"],
    "itr": ["income tax"],
    "local": ["local content"],
    "bis": ["bis certification"],
    "declaration": ["debarment", "blacklisting"],
}
LABELS = {
    "organization": r"organi[sz]ation(?: name)?|legal name|company name",
    "pan": "pan(?: number)?",
    "gstin": "gstin",
    "turnover": r"(?:annual )?turnover(?: \(inr\))?",
    "expiry_date": "expiry date|valid until|valid through",
    "issue_date": "issue date",
    "registration": "registration (?:number|no.)|udyam number",
    "certificate": "certificate (?:number|no.)",
    "address": "address",
    "financial_year": "financial year",
    "signatory": "authorized signatory",
    "local_content": "local content(?: percentage)?",
    "experience": "experience(?: years)?",
    "declaration": "declaration",
}
PAN_TOKEN = re.compile(r"(?<![A-Z0-9])[A-Z0-9]{10}(?![A-Z0-9])", re.I)
GSTIN_TOKEN = re.compile(
    r"(?<![A-Z0-9])[0-9OQDILZSBG](?:[ \t]*[A-Z0-9]){14}(?![A-Z0-9])", re.I
)
OCR_TO_DIGIT = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "G": "6", "B": "8"}
OCR_TO_LETTER = {"0": "O", "1": "I", "2": "Z", "5": "S", "6": "G", "8": "B"}
GST_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
GSTIN_SHAPE = re.compile(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9]")
PAN_SHAPE = re.compile(r"[A-Z]{5}[0-9]{4}[A-Z]")
FIELD_LABELS = (
    r"legal\s+name(?:\s+of\s+(?:the\s+)?business)?|name\s+of\s+business",
    r"trade\s+name",
    r"constitution\s+of\s+business",
    r"address\s+of\s+principal\s+place(?:\s+of\s+business)?|principal\s+place\s+of\s+business",
    r"date\s+of\s+liability|date\s+of\s+registration|effective\s+date\s+of\s+registration",
    r"type\s+of\s+registration",
    r"date\s+of\s+issue\s+of\s+certificate",
)
ADDRESS_COMPONENTS = (
    ("building_flat", r"building\s*(?:no\.?|number)\s*/\s*flat\s*(?:no\.?)?"),
    ("premises", r"name\s+of\s+premises\s*/\s*building"),
    ("road_street", r"road\s*/\s*street"),
    ("nearby_landmark", r"nearby\s+landmark"),
    ("locality", r"locality\s*/\s*sub\s*locality"),
    ("city_town_village", r"city\s*/\s*town\s*/\s*village"),
    ("district", r"district"),
    ("state", r"state"),
    ("pin_code", r"pin\s*code"),
)


def gstin_checksum_valid(value):
    total, factor = 0, 2
    for character in reversed(value[:14]):
        product = GST_ALPHABET.index(character) * factor
        total += product // 36 + product % 36
        factor = 1 if factor == 2 else 2
    return value[-1] == GST_ALPHABET[(36 - total % 36) % 36]


def normalize_gstin_candidate(raw):
    raw = re.sub(r"\s+", "", raw.upper())
    if len(raw) != 15:
        return None
    chars = list(raw)
    for index in (0, 1, 7, 8, 9, 10, 12):
        chars[index] = OCR_TO_DIGIT.get(chars[index], chars[index])
    for index in (2, 3, 4, 5, 6, 11, 13):
        chars[index] = OCR_TO_LETTER.get(chars[index], chars[index])
    prefix = "".join(chars[:14])
    if not re.fullmatch(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z", prefix):
        return None
    prefixes = {prefix}
    for index in (2, 3, 4, 5, 6):
        if prefix[index] in "IJ":
            alternate = list(prefix)
            alternate[index] = "J" if prefix[index] == "I" else "I"
            prefixes.add("".join(alternate))
    valid = set()
    for option in prefixes:
        total, factor = 0, 2
        for character in reversed(option):
            product = GST_ALPHABET.index(character) * factor
            total += product // 36 + product % 36
            factor = 1 if factor == 2 else 2
        expected = GST_ALPHABET[(36 - total % 36) % 36]
        observed = chars[-1]
        confusion = ("0OQD", "1IL", "2Z", "5S", "6G", "8B", "IJ")
        if observed == expected or any(observed in group and expected in group for group in confusion):
            valid.add(option + expected)
    return next(iter(valid)) if len(valid) == 1 else None


def _field(value, page, quote, validation="Extracted"):
    return {
        "value": value,
        "page": page.get("page"),
        "confidence": page.get("confidence"),
        "boxes": [],
        "quote": quote[:300],
        "source": page.get("source", "OCR"),
        "validation": validation,
    }


def _labelled_value(text, label_pattern, stop_patterns=FIELD_LABELS):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    label = re.compile(label_pattern, re.I)
    stops = [re.compile(pattern, re.I) for pattern in stop_patterns if pattern != label_pattern]
    for index, line in enumerate(lines):
        match = label.search(line)
        if not match:
            continue
        tail = line[match.end():].strip(" :|_\t-–—")
        if tail:
            next_stop = [s.search(tail).start() for s in stops if s.search(tail)]
            if next_stop:
                tail = tail[:min(next_stop)].strip(" :|_\t-–—")
            tail = re.sub(r"^(?:,\s*)?if\s+any\b", "", tail, flags=re.I).strip(" :|_\t-–—")
            if len(tail) > 1:
                return tail, line
        for candidate in lines[index + 1:index + 6]:
            if any(stop.search(candidate) for stop in stops):
                break
            value = candidate.strip(" :|_\t-–—")
            if value and not re.fullmatch(r"\d{1,2}\.?", value):
                return value, candidate
    return None, ""


def _gstin_from_pages(pages):
    raw_candidates = set()
    for page in pages:
        for line in page["text"].splitlines():
            if re.search(r"registration\s*(?:number|no\.?|id)", line, re.I):
                match = re.search(r"registration\s*(?:number|no\.?|id)\s*:?\s*(.*)", line, re.I)
                source = match.group(1) if match else line
                raw_candidates.update(re.sub(r"\s+", "", x) for x in GSTIN_TOKEN.findall(source.upper()))
        raw_candidates.update(re.sub(r"\s+", "", x) for x in GSTIN_TOKEN.findall(page["text"].upper()))
    normalized = {value for raw in raw_candidates if (value := normalize_gstin_candidate(raw))}
    return next(iter(normalized)) if len(normalized) == 1 else None


def _pan_from_pages(pages):
    raw_candidates = set()
    for page in pages:
        text = page["text"]
        for line in text.splitlines():
            if re.search(r"\bpan(?:\s+(?:number|no\.?))?\b", line, re.I):
                raw_candidates.update(x.upper() for x in PAN_TOKEN.findall(line))
        raw_candidates.update(x.upper() for x in PAN_TOKEN.findall(text.upper()))
    normalized = set()
    for candidate in raw_candidates:
        chars = list(candidate)
        for index in range(5):
            chars[index] = {"0": "O", "1": "I", "2": "Z", "5": "S", "6": "G", "8": "B"}.get(chars[index], chars[index])
        for index in range(5, 9):
            chars[index] = OCR_TO_DIGIT.get(chars[index], chars[index])
        chars[9] = {"0": "O", "1": "I", "2": "Z", "5": "S", "6": "G", "8": "B"}.get(chars[9], chars[9])
        value = "".join(chars)
        if PAN_SHAPE.fullmatch(value):
            normalized.add(value)
    return next(iter(normalized)) if len(normalized) == 1 else None


def _structured_gst_fields(pages):
    fields = {}
    extractors = {
        "organization": r"legal\s+name(?:\s+of\s+(?:the\s+)?business)?|name\s+of\s+business",
        "trade_name": r"trade\s+name",
        "constitution": r"constitution\s+of\s+business",
        "date_of_liability": r"date\s+of\s+liability|date\s+of\s+registration|effective\s+date\s+of\s+registration",
        "registration_type": r"type\s+of\s+registration",
        "certificate_issue_date": r"date\s+of\s+issue\s+of\s+certificate",
    }
    dates = re.compile(r"(?<!\d)(?:\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}-\d{1,2}-\d{1,2})(?!\d)")
    for page in pages:
        text = page["text"]
        for key, label in extractors.items():
            value, quote = _labelled_value(text, label)
            if value and key in ("date_of_liability", "certificate_issue_date"):
                match = dates.search(value)
                value = match.group(0) if match else None
            if value and key not in fields:
                fields[key] = _field(value, page, quote)

        address_lines = []
        for key, label in ADDRESS_COMPONENTS:
            pattern = re.compile(r"\b(?:" + label + r")\s*:?\s*(.*)", re.I)
            values = []
            for line in text.splitlines():
                match = pattern.search(line)
                if not match:
                    continue
                tail = re.split(r"[|_=~]+|[“”‘’]+", match.group(1), maxsplit=1)[0]
                words = [word.strip(" .,';:|_-") for word in re.findall(r"[A-Za-z0-9][A-Za-z0-9.'#/-]*", tail)]
                words = [word for word in words if word]
                if key == "building_flat":
                    number = re.search(r"\d+[A-Za-z]?(?:[-/]\w+)?", " ".join(words))
                    value = number.group(0) if number else ""
                else:
                    limits = {"premises": 4, "road_street": 4, "nearby_landmark": 4, "locality": 4, "city_town_village": 1, "district": 2, "state": 2, "pin_code": 1}
                    value = " ".join(words[:limits.get(key, 3)])
                if value:
                    values.append(value)
            if values:
                value = max(set(values), key=lambda item: (sum(ch.isalnum() for ch in item) / len(item), len(item)))
                address_lines.append(f"{key.replace('_', ' ')}: {value}")
        if len(address_lines) >= 3 and "address" not in fields:
            fields["address"] = _field("; ".join(address_lines), page, " · ".join(address_lines))
        if "address" not in fields:
            value, quote = _labelled_value(text, r"address\s+of\s+principal\s+place(?:\s+of\s+business)?|principal\s+place\s+of\s+business")
            if value:
                fields["address"] = _field(value, page, quote)
    return fields


def _specialized_identity_fields(pages, category):
    fields = {}
    if category == "gst":
        fields = _structured_gst_fields(pages)
        gstin = _gstin_from_pages(pages)
        if gstin:
            page = next((p for p in pages if gstin in p["text"].upper()), pages[0])
            fields["gstin"] = _field(gstin, page, "GSTIN structure and checksum passed", "Structure and checksum pass")
    elif category == "pan":
        pan = _pan_from_pages(pages)
        if pan:
            page = next((p for p in pages if re.search(PAN_TOKEN, p["text"], re.I)), pages[0])
            fields["pan"] = _field(pan, page, "PAN structure passed", "Structure pass")
            name, quote = _labelled_value("\n".join(p["text"] for p in pages), r"(?:name\s+of\s+(?:the\s+)?holder|holder\s+name|name)")
            if name:
                name = re.sub(r"[^A-Za-z .'-]", "", name).strip(" .'-")
                if len(name.split()) >= 2:
                    fields["organization"] = _field(name, page, quote)
    return fields


class RuleClassifier:
    def classify(self, text, declared):
        ranks = sorted(
            (
                (sum(k in text.casefold() for k in keys), cat)
                for cat, keys in KEYWORDS.items()
            ),
            reverse=True,
        )
        confident = ranks[0][0] > 0 and ranks[0][0] > ranks[1][0]
        return {
            "category": ranks[0][1] if confident else declared,
            "method": (
                "Text keyword rules" if confident else "Uploader category fallback"
            ),
            "certainty": "Rule match" if confident else "Uncertain",
        }


classifier = RuleClassifier()


def extract_fields(pages, category=None):
    fields = {}
    for p in pages:
        for key, label in LABELS.items():
            match = re.search(
                r"(?im)^[^\S\r\n]*(?:"
                + label
                + r")[^\S\r\n]*[:\-][^\S\r\n]*([^\r\n]{1,220})",
                p["text"],
            )
            if not match and key in ("pan", "gstin"):
                pattern = (
                    r"[A-Z]{5}\d{4}[A-Z]"
                    if key == "pan"
                    else r"\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]"
                )
                match = re.search(r"\b(" + pattern + r")\b", p["text"])
            if not match:
                continue
            value = match.group(1).strip()
            words = {w.casefold().strip(".,:") for w in value.split()}
            supporting = [
                w
                for w in p.get("words", [])
                if w["text"].casefold().strip(".,:") in words
            ]
            confidences = [
                w["confidence"] for w in supporting if w.get("confidence") is not None
            ]
            if key == "turnover":
                value = re.sub(r"^(?:INR|Rs\.?|₹)\s*", "", value, flags=re.I)
                number = re.fullmatch(r"([\d,.]+)\s*(crores?|lakhs?)?", value, re.I)
                if number:
                    try:
                        factor = (
                            10_000_000
                            if (number[2] or "").lower().startswith("crore")
                            else 100_000 if number[2] else 1
                        )
                        value = format(
                            float(number[1].replace(",", "")) * factor, ".2f"
                        ).removesuffix(".00")
                    except ValueError:
                        pass
            if key in ("expiry_date", "issue_date"):
                for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %b %Y", "%d %B %Y"):
                    try:
                        value = datetime.strptime(value, fmt).date().isoformat()
                        break
                    except ValueError:
                        continue
            fields.setdefault(
                key,
                {
                    "value": value,
                    "page": p["page"],
                    "confidence": min(confidences) if confidences else None,
                    "boxes": [w["bbox"] for w in supporting],
                    "quote": match.group(0).strip(),
                    "source": p["source"],
                    "validation": "Extracted",
                },
            )
    fields.update(_specialized_identity_fields(pages, category))
    return fields


def recognize(image):
    image = ImageOps.autocontrast(ImageOps.grayscale(image))
    image.thumbnail((2600, 3200))
    buf = BytesIO()
    image.save(buf, format="PNG")
    proc = subprocess.run(
        [sys.executable, str(ROOT.parent / "scripts" / "ocr" / "recognize.py")],
        input=buf.getvalue(),
        capture_output=True,
        timeout=35,
    )
    if proc.returncode:
        raise ValueError(
            "OCR engine unavailable or unable to read the scan. Check English tessdata, retry, or request manual review."
        )
    data = json.loads(proc.stdout)
    return data["text"], data["engine"], data["confidence"], data["words"]


def extract_pages(data, mime):
    pages = []
    if mime == "application/pdf":
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            for p in pdf:
                text = p.get_text().strip()
                if len(text) > 15:
                    source = "Embedded PDF text"
                    confidence = None
                    words = []
                else:
                    zoom = min(2, 2400 / max(p.rect.width, p.rect.height, 1))
                    pix = p.get_pixmap(
                        matrix=pymupdf.Matrix(zoom, zoom),
                        colorspace=pymupdf.csGRAY,
                        alpha=False,
                    )
                    text, source, confidence, words = recognize(
                        Image.frombytes("L", (pix.width, pix.height), pix.samples)
                    )
                pages.append(
                    {
                        "text": text[:30000],
                        "source": source,
                        "confidence": confidence,
                        "words": words[:5000],
                        "page": p.number + 1,
                    }
                )
    else:
        with Image.open(BytesIO(data)) as img:
            text, source, confidence, words = recognize(img)
        pages.append(
            {
                "text": text[:30000],
                "source": source,
                "confidence": confidence,
                "words": words[:5000],
                "page": 1,
            }
        )
    return pages


def process(job_id):
    with SLOTS, Session() as db:
        claim = db.execute(
            update(Job)
            .where(Job.id == job_id, Job.state == "Queued")
            .values(state="Extracting", updated_at=now())
        )
        if claim.rowcount != 1:
            return
        job = db.get(Job, job_id)
        doc = db.get(Document, job.document_id)
        try:
            job.state = doc.status = "Extracting"
            job.updated_at = now()
            db.commit()
            pages = extract_pages(storage.path(doc.storage_key).read_bytes(), doc.mime)
            doc.pages = pages
            doc.source = ", ".join(dict.fromkeys(p["source"] for p in pages))
            doc.fields = extract_fields(pages, doc.category)
            doc.classification = classifier.classify(
                "\n".join(p["text"] for p in pages), doc.category
            )
            doc.status = (
                "Completed"
                if doc.fields and any(p["text"].strip() for p in pages)
                else "Manual review required"
            )
            doc.error = (
                ""
                if doc.status == "Completed"
                else "No structured fields could be extracted. Inspect the source document."
            )
        except Exception as exc:
            db.rollback()
            job = db.get(Job, job_id)
            doc = db.get(Document, job.document_id)
            doc.status = "Failed"
            doc.error = (
                str(exc)[:300]
                if isinstance(exc, ValueError)
                else "Processing failed or timed out. Retry or inspect the original file."
            )
        job.state = doc.status
        job.error = doc.error
        job.updated_at = now()
        audit(
            db,
            doc.uploader_id,
            "Processed document",
            "document",
            doc.id,
            source=doc.source,
            status=doc.status,
        )
        audit(
            db,
            doc.uploader_id,
            "Classified document",
            "document",
            doc.id,
            classification=doc.classification,
        )
        if doc.bid_id:
            bid = db.scalar(select(Bid).where(Bid.id == doc.bid_id).with_for_update())
            evaluate(db, bid, doc.uploader_id)
            notify(
                db,
                audience(db, bid),
                f"Document processing · {doc.status}",
                doc.name,
                "/documents/" + doc.id,
            )
            if bid.indicators:
                notify(
                    db,
                    audience(db, bid),
                    "Compliance findings",
                    bid.indicators[0]["reason"],
                    "/bids/" + bid.id,
                )
        db.commit()
