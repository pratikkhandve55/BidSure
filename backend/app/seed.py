"""Isolated, deterministic fictional records for the local evaluation workspace."""

import random
from datetime import timedelta
from sqlalchemy import delete, select
from .auth import hasher
from .db import Base, MODE, now
from .demo_assets import make_evidence
from .models import *
from .processing import classifier, extract_fields, extract_pages
from .rules import CATEGORIES, evaluate
from .storage import storage
from .utils import audit, row

SUPPLIERS = [
    "Meridian Industrial Systems",
    "Aarav Engineering Works",
    "Verdant Office Solutions",
    "Triveni Infrastructure",
    "Sahyadri Electronics",
    "Aranya Technologies",
    "Kaveri Medical Systems",
    "Indus Field Services",
    "Prism Scientific Supply",
    "Cedarline Equipment",
    "Lotus Fleet Services",
    "Aster Instrumentation",
    "Alloybridge Industries",
    "Terracotta Works",
]
TENDERS = [
    ("Supply of industrial safety equipment", "Industrial supplies", "Public Works"),
    ("District hospital diagnostic equipment", "Healthcare", "Health Services"),
    ("IT infrastructure modernization", "Technology", "Information Systems"),
    ("Municipal water treatment upgrade", "Infrastructure", "Water Resources"),
    ("Office furniture and fittings", "Office supplies", "General Administration"),
    ("Solar street lighting installation", "Energy", "Urban Development"),
    (
        "Laboratory instruments and consumables",
        "Scientific equipment",
        "Research Services",
    ),
    ("Road maintenance and resurfacing", "Infrastructure", "Public Works"),
    ("Electrical distribution components", "Energy", "Power Services"),
    ("Digital records management system", "Technology", "Information Systems"),
    ("Emergency response vehicles", "Transport", "Fleet Management"),
    ("Regional training centre equipment", "Education", "Skills Development"),
    ("Fire safety inspection services", "Industrial supplies", "Public Works"),
    ("Water quality monitoring stations", "Scientific equipment", "Water Resources"),
    ("Primary health centre refurbishment", "Healthcare", "Health Services"),
    ("Network infrastructure maintenance", "Technology", "Information Systems"),
]


def seed(db):
    stamp = now()
    marker = db.get(Config, "workspace_mode")
    if marker:
        if marker.value.get("mode") != MODE:
            raise RuntimeError("Use a separate database for each workspace mode")
        return
    db.add(Config(id="workspace_mode", value={"mode": MODE}))
    db.flush()
    if MODE != "demo":
        db.commit()
        return
    rng = random.Random(731)
    org = Organization(id="ORG-PROCUREMENT", name="Central Procurement Office")
    db.add(org)
    db.flush()
    pw = hasher.hash("BidSure-Demo-2026!")
    officer = User(
        id="USR-OFFICER",
        org_id=org.id,
        name="Ananya Rao",
        role="officer",
        email="officer@bidsure.demo",
        password_hash=pw,
    )
    administrator = User(
        id="USR-ADMIN",
        org_id=org.id,
        name="Dev Mehta",
        role="admin",
        email="admin@bidsure.demo",
        password_hash=pw,
    )
    db.add_all([officer, administrator])
    db.flush()
    vendors = []
    for i, name in enumerate(SUPPLIERS):
        pan = f"DEMOP{2100+i}A"
        o = Organization(
            id=f"ORG-V{i:03}",
            name=name,
            pan=pan,
            gstin=f"27{pan}1Z5",
            address="Pune, Maharashtra",
        )
        db.add(o)
        db.flush()
        u = User(
            id=f"USR-V{i:03}",
            org_id=o.id,
            name="Riya Shah" if not i else name + " representative",
            role="vendor",
            email="vendor@bidsure.demo" if not i else f"supplier{i}@bidsure.demo",
            password_hash=pw,
        )
        db.add(u)
        db.flush()
        vendors.append((u, o))
    db.add(
        Config(
            id="sources",
            value={
                k: v
                for k, v in {
                    "gst": "GST registry",
                    "pan": "PAN registry",
                    "udyam": "Udyam / MSME",
                    "startup": "Startup India",
                    "mca": "MCA",
                    "epfo": "EPFO",
                    "esic": "ESIC",
                }.items()
            },
        )
    )
    tenders = []
    for i, (title, cat, dept) in enumerate(TENDERS):
        t = Tender(
            id=f"TND-{stamp.year}-{1041+i}",
            owner_id=officer.id,
            title=title,
            description=f"Supply, delivery and commissioning for the {dept.lower()} programme. Bidders should provide itemized evidence against each eligibility requirement.",
            organization=org.name,
            department=dept,
            category=cat,
            location=["Pune", "Mumbai", "New Delhi", "Bengaluru"][i % 4],
            value=[4500000, 12750000, 8300000, 24200000, 1650000][i % 5],
            opens=stamp - timedelta(days=84),
            deadline=stamp + timedelta(days=(i * 7) % 32 + 1),
            status="Published" if i < 13 else "Closed" if i < 15 else "Draft",
            created_at=stamp - timedelta(days=84 - i),
            details={
                "technical": "Provide evidence of capacity and prior delivery.",
                "financial": "Submit a signed turnover statement where specified.",
                "instructions": "Upload a legible copy of each required document and confirm your organization details.",
            },
        )
        db.add(t)
        db.flush()
        tenders.append(t)
        for cat in ["gst", "pan", "technical"] + (["turnover"] if i % 3 == 0 else []):
            conditions = {
                "expiry": cat == "technical",
                "manual": cat == "technical" and i == 4,
                "method": (
                    "External registry"
                    if i == 7 and cat == "gst"
                    else "Document evidence"
                ),
            }
            if cat == "turnover":
                conditions.update(threshold=2000000, field="turnover")
            db.add(
                Requirement(
                    tender_id=t.id,
                    name=CATEGORIES[cat],
                    category=cat,
                    mandatory=cat != "turnover",
                    conditions=conditions,
                )
            )
    db.flush()
    pairs = [(t, v) for t in tenders[:-1] for v in vendors]
    rng.shuffle(pairs)
    index = 0
    for week, count in enumerate([4, 7, 5, 9, 6, 12, 8, 15]):
        for n in range(count):
            t, (u, o) = pairs[index]
            index += 1
            days_ago = (7 - week) * 7 + (count - 1 - n) * 6 / max(1, count - 1)
            at = stamp - timedelta(days=days_ago, minutes=13 + index)
            b = Bid(
                id=f"BID-{stamp.year}-{2000+index}",
                tender_id=t.id,
                org_id=o.id,
                owner_id=u.id,
                status="Submitted",
                created_at=at - timedelta(days=2),
                submitted_at=at,
                declaration=row(o, ("id",)),
            )
            db.add(b)
            db.flush()
            for req in db.scalars(
                select(Requirement).where(Requirement.tender_id == t.id)
            ):
                cat = req.category
                if index % 9 == 0 and cat == "pan":
                    continue
                scenario = (
                    "expired"
                    if index % 10 == 0 and cat == "technical"
                    else (
                        "mismatch"
                        if index % 13 == 0 and cat == "gst"
                        else (
                            "low_quality"
                            if index == 17 and cat == "pan"
                            else "standard"
                        )
                    )
                )
                data, mime, name = make_evidence(cat, o.name, o.pan, o.gstin, scenario)
                doc = Document(
                    tender_id=t.id,
                    bid_id=b.id,
                    uploader_id=u.id,
                    name=name,
                    mime=mime,
                    size=len(data),
                    category=cat,
                    storage_key=storage.put(data),
                    created_at=at - timedelta(hours=2),
                )
                try:
                    pages = extract_pages(data, mime)
                    doc.pages = pages
                    doc.fields = extract_fields(pages, cat)
                    doc.source = pages[0]["source"]
                    doc.classification = classifier.classify(pages[0]["text"], cat)
                    doc.status = "Completed" if doc.fields else "Manual review required"
                    doc.error = (
                        "" if doc.fields else "No structured fields were legible."
                    )
                except Exception:
                    doc.status = "Failed"
                    doc.error = (
                        "Demo scan could not be read using the installed OCR engine."
                    )
                db.add(doc)
                db.flush()
                db.add(
                    Job(
                        document_id=doc.id,
                        state=doc.status,
                        created_at=at,
                        updated_at=at,
                        error=doc.error or "",
                    )
                )
            evaluate(db, b, u)
            db.flush()
            if index % 3 != 0 and days_ago > 2:
                b.status = (
                    "Approved"
                    if b.compliance == "Compliant"
                    else "Clarification requested"
                )
                db.add(
                    Decision(
                        bid_id=b.id,
                        officer_id=officer.id,
                        status=b.status,
                        remarks=(
                            "Local supporting documents reviewed."
                            if b.status == "Approved"
                            else "Please supply updated evidence for the flagged requirement."
                        ),
                        created_at=min(stamp, at + timedelta(days=1)),
                    )
                )
            db.add(
                Audit(
                    actor_id=u.id,
                    action="Submitted bid",
                    entity="bid",
                    entity_id=b.id,
                    created_at=at,
                    details={"tender": t.title},
                )
            )
    for i, u in enumerate([officer, administrator, vendors[0][0]]):
        db.add(
            Notice(
                user_id=u.id,
                title="Demonstration workspace ready",
                message="This workspace contains fictional tenders, suppliers and supporting documents.",
                route="/help",
            )
        )
    db.commit()


def reset_demo_data(db):
    if MODE != "demo":
        raise ValueError("Isolated demo database required")
    old = [
        *db.scalars(select(Document.storage_key)),
        *db.scalars(select(Report.storage_key)),
    ]
    for tab in reversed(Base.metadata.sorted_tables):
        db.execute(delete(tab))
    db.expunge_all()
    seed(db)
    for k in old:
        storage.path(k).unlink(missing_ok=True)
