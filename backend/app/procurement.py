from pathlib import Path
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import delete, select
from .contracts import TenderOut, BidOut, DocumentOut, FindingOut
from .auth import current
from .db import db_session, now
from .models import (
    Bid,
    Decision,
    Document,
    Job,
    Organization,
    Requirement,
    Result,
    Tender,
    User,
)
from .processing import LABELS, process
from .rules import CATEGORIES, evaluate, setting
from .schemas import BidEdit, Correction, DecisionIn, ReviewIn, StartBid, TenderIn
from .storage import MAX_BYTES, storage, validate
from .utils import (
    access_bid,
    audit,
    audience,
    editable,
    fail,
    get,
    notify,
    row,
    staff,
    tender_open,
)

router = APIRouter(tags=["Procurement"])


def visible_tender(db, u, identity):
    t = get(db, Tender, identity)
    if u.role == "vendor" and t.status == "Draft":
        fail("Tender not found", 404)
    return t


def write_tender(db, u, data, t):
    for k, v in data.model_dump(exclude={"requirements"}).items():
        setattr(t, k, v)
    db.add(t)
    db.flush()
    db.execute(delete(Requirement).where(Requirement.tender_id == t.id))
    categories = setting(db, "categories", CATEGORIES)
    for r in data.requirements:
        if r.category not in categories:
            fail("Unknown document category", 422)
        db.add(Requirement(tender_id=t.id, **r.model_dump(mode="json")))
    audit(
        db,
        u,
        "Saved tender and requirements",
        "tender",
        t.id,
        count=len(data.requirements),
    )
    db.commit()
    return row(t)


@router.post("/tenders", status_code=201, response_model=TenderOut)
def create_tender(data: TenderIn, u=Depends(current), db=Depends(db_session)):
    staff(u)
    return write_tender(db, u, data, Tender(owner_id=u.id))


@router.put("/tenders/{identity}", response_model=TenderOut)
def edit_tender(
    identity: str, data: TenderIn, u=Depends(current), db=Depends(db_session)
):
    staff(u)
    t = get(db, Tender, identity, lock=True)
    if t.status != "Draft":
        fail("Only draft tender terms may be changed", 409)
    return write_tender(db, u, data, t)


@router.post("/tenders/{identity}/status/{action}", response_model=TenderOut)
def change_tender(
    identity: str, action: str, u=Depends(current), db=Depends(db_session)
):
    staff(u)
    t = get(db, Tender, identity, lock=True)
    target = {
        ("Draft", "publish"): "Published",
        ("Published", "close"): "Closed",
        ("Closed", "archive"): "Archived",
    }.get((t.status, action))
    if not target:
        fail("This transition is unavailable", 409)
    if target == "Published":
        if t.deadline <= now() or not db.scalar(
            select(Requirement.id).where(Requirement.tender_id == t.id)
        ):
            fail(
                "Set a future deadline and at least one requirement before publishing",
                422,
            )
        notify(
            db,
            db.scalars(select(User).where(User.role == "vendor")),
            "Tender published",
            t.title,
            "/tenders/" + t.id,
        )
    audit(db, u, "Changed tender status", "tender", t.id, previous=t.status, new=target)
    t.status = target
    db.commit()
    return row(t)


@router.delete("/tenders/{identity}")
def remove_tender(identity: str, u=Depends(current), db=Depends(db_session)):
    staff(u)
    t = get(db, Tender, identity, lock=True)
    if t.status != "Draft":
        fail("Only drafts can be deleted", 409)
    attachments = db.scalars(select(Document).where(Document.tender_id == t.id)).all()
    for d in attachments:
        db.delete(d)
    db.execute(delete(Requirement).where(Requirement.tender_id == t.id))
    audit(db, u, "Deleted draft tender", "tender", t.id)
    db.delete(t)
    db.commit()
    for d in attachments:
        storage.path(d.storage_key).unlink(missing_ok=True)
    return {"ok": True}


@router.post("/bids", status_code=201, response_model=BidOut)
def start_bid(data: StartBid, u=Depends(current), db=Depends(db_session)):
    if u.role != "vendor":
        fail("Vendor account required", 403)
    t = get(db, Tender, data.tender_id, lock=True)
    if not tender_open(t):
        fail("This tender is not accepting new bids", 409)
    org = get(db, Organization, u.org_id)
    existing = db.scalar(select(Bid).where(Bid.tender_id == t.id, Bid.org_id == org.id))
    if existing:
        return row(existing)
    bid = Bid(
        tender_id=t.id, owner_id=u.id, org_id=org.id, declaration=row(org, ("id",))
    )
    db.add(bid)
    db.flush()
    evaluate(db, bid, u)
    audit(db, u, "Started draft bid", "bid", bid.id)
    db.commit()
    return row(bid)


def vendor_edit(db, u, identity):
    if u.role != "vendor":
        fail("Vendor account required", 403)
    b = access_bid(db, u, identity, True)
    editable(b)
    if b.status == "Draft" and not tender_open(get(db, Tender, b.tender_id)):
        fail("The submission window is closed", 409)
    return b


@router.put("/bids/{identity}", response_model=BidOut)
def edit_bid(identity: str, data: BidEdit, u=Depends(current), db=Depends(db_session)):
    b = vendor_edit(db, u, identity)
    b.declaration = data.declaration.model_dump()
    evaluate(db, b, u)
    audit(db, u, "Updated bid declaration", "bid", b.id)
    db.commit()
    return row(b)


@router.post("/bids/{identity}/submit", response_model=BidOut)
def submit_bid(identity: str, u=Depends(current), db=Depends(db_session)):
    b = vendor_edit(db, u, identity)
    evaluate(db, b, u)
    db.flush()
    if not b.declaration.get("name"):
        fail("Complete the bidder declaration", 422)
    results = db.scalars(
        select(Result)
        .join(Requirement)
        .where(Result.bid_id == b.id, Requirement.mandatory == True)
    ).all()
    if any(r.status == "Missing document" for r in results):
        fail("Upload each mandatory document before submitting", 422)
    if db.scalar(
        select(Document.id).where(
            Document.bid_id == b.id,
            Document.current == True,
            Document.status.in_(["Queued", "Extracting"]),
        )
    ):
        fail("Wait for document processing to finish", 409)
    b.status = "Submitted"
    b.submitted_at = now()
    audit(db, u, "Submitted bid", "bid", b.id)
    notify(
        db,
        [
            *audience(db, b),
            *db.scalars(select(User).where(User.role.in_(["officer", "admin"]))),
        ],
        "Bid submitted",
        b.id,
        "/bids/" + b.id,
    )
    db.commit()
    return row(b)


@router.post("/bids/{identity}/decisions", response_model=BidOut)
def decide(identity: str, data: DecisionIn, u=Depends(current), db=Depends(db_session)):
    staff(u)
    b = access_bid(db, u, identity, True)
    if b.status in ("Approved", "Rejected"):
        fail("A final decision has already been recorded", 409)
    if data.status in ("Approved", "Rejected") and db.scalar(select(Document.id).where(Document.bid_id==b.id,Document.current==True,Document.status.in_(["Queued","Extracting"]))):
        fail("Wait for active evidence processing before recording a final decision",409)
    if data.status == "Approved" and b.compliance != "Compliant":
        fail("Resolve mandatory findings before approval", 409)
    db.add(Decision(bid_id=b.id, officer_id=u.id, **data.model_dump()))
    audit(
        db,
        u,
        "Recorded officer decision",
        "bid",
        b.id,
        previous=b.status,
        new=data.status,
        remarks=data.remarks,
    )
    b.status = data.status
    notify(db, audience(db, b), "Bid decision updated", data.status, "/bids/" + b.id)
    db.commit()
    return row(b)


@router.post("/compliance/{identity}/review", response_model=FindingOut)
def review(identity: str, data: ReviewIn, u=Depends(current), db=Depends(db_session)):
    staff(u)
    r = get(db, Result, identity)
    b = access_bid(db, u, r.bid_id, True)
    if b.status in ("Approved", "Rejected"):
        fail("The decision is final", 409)
    if data.status == "Compliant" and not r.document_id:
        fail("A supporting document is required", 422)
    before = r.status
    r.status = data.status
    r.remarks = data.remarks
    r.reviewed_by = u.id
    r.explanation = data.remarks
    r.source = "Manual officer review"
    r.created_at = now()
    audit(
        db,
        u,
        "Reviewed requirement",
        "bid",
        b.id,
        requirement=r.requirement_id,
        previous=before,
        new=r.status,
        remarks=r.remarks,
    )
    evaluate(db, b, u)
    db.commit()
    return row(r)


def doc_access(db, u, identity):
    d = get(db, Document, identity)
    if d.bid_id:
        access_bid(db, u, d.bid_id)
    else:
        visible_tender(db, u, d.tender_id)
    return d


def safe_name(name):
    return (
        "".join(c for c in Path(name or "evidence").name if c.isprintable())[:180]
        or "evidence"
    )


@router.post("/documents", status_code=201, response_model=DocumentOut)
def upload(
    tasks: BackgroundTasks,
    file: UploadFile = File(...),
    category: str = Form(...),
    bid_id: str = Form(""),
    tender_id: str = Form(""),
    u=Depends(current),
    db=Depends(db_session),
):
    if bid_id:
        b = vendor_edit(db, u, bid_id)
        tender_id = b.tender_id
        if not db.scalar(
            select(Requirement.id).where(
                Requirement.tender_id == tender_id, Requirement.category == category
            )
        ):
            fail("Choose a configured tender category", 422)
    else:
        staff(u)
        t = get(db, Tender, tender_id, lock=True)
        if t.status != "Draft":
            fail("Tender attachments are locked after publication", 409)
    cap = setting(db, "policy", {}).get("upload_mb", 12) * 1024 * 1024
    data = file.file.read(cap + 1)
    mime = file.content_type
    if len(data) > cap:
        fail(f"File exceeds the workspace limit of {cap//1024//1024} MB", 413)
    validate(data, mime)
    previous = (
        db.scalar(
            select(Document).where(
                Document.bid_id == bid_id,
                Document.category == category,
                Document.current == True,
            )
        )
        if bid_id
        else None
    )
    if previous and previous.status in ("Queued", "Extracting"):
        fail("Wait for the current job before replacing the file", 409)
    if previous:
        previous.current = False
    stored = storage.put(data)
    try:
        d = Document(
            tender_id=tender_id,
            bid_id=bid_id or None,
            uploader_id=u.id,
            category=category,
            name=safe_name(file.filename),
            storage_key=stored,
            mime=mime,
            size=len(data),
            replaces_id=previous.id if previous else None,
            status="Queued" if bid_id else "Attached",
        )
        db.add(d)
        db.flush()
        if bid_id:
            j = Job(document_id=d.id)
            db.add(j)
            db.flush()
            tasks.add_task(process, j.id)
        audit(
            db,
            u,
            "Replaced document" if previous else "Uploaded document",
            "document",
            d.id,
            previous=previous.id if previous else None,
        )
        db.commit()
    except Exception:
        storage.path(stored).unlink(missing_ok=True)
        raise
    return row(d, ("storage_key", "pages"))


@router.get("/documents/{identity}/file")
def download_doc(
    identity: str, inline: bool = False, u=Depends(current), db=Depends(db_session)
):
    d = doc_access(db, u, identity)
    if setting(db, "policy", {}).get("audit_downloads", True):
        audit(
            db,
            u,
            "Previewed document" if inline else "Downloaded document",
            "document",
            d.id,
        )
        db.commit()
    return FileResponse(
        storage.path(d.storage_key),
        media_type=d.mime,
        filename=d.name,
        content_disposition_type="inline" if inline else "attachment",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


def unlocked_doc(db, u, identity):
    d = doc_access(db, u, identity)
    if not d.bid_id or not d.current:
        fail("Historical evidence is read-only", 409)
    b = access_bid(db, u, d.bid_id, True)
    if u.role == "vendor":
        vendor_edit(db, u, b.id)
    elif b.status in ("Approved", "Rejected"):
        fail("Finalized evidence is locked", 409)
    return d, b


@router.post("/documents/{identity}/{action}")
def job_action(
    identity: str,
    action: str,
    tasks: BackgroundTasks,
    u=Depends(current),
    db=Depends(db_session),
):
    d, b = unlocked_doc(db, u, identity)
    if action == "retry" and d.status in (
        "Failed",
        "Cancelled",
        "Manual review required",
    ):
        d.status = "Queued"
        d.error = ""
        j = Job(document_id=d.id)
        db.add(j)
        db.flush()
        tasks.add_task(process, j.id)
    elif action == "cancel" and d.status == "Queued":
        from sqlalchemy import update

        changed = db.execute(
            update(Job)
            .where(Job.document_id == d.id, Job.state == "Queued")
            .values(state="Cancelled")
        )
        if not changed.rowcount:
            fail("Processing already started", 409)
        d.status = "Cancelled"
    else:
        fail("This processing action is unavailable", 409)
    audit(db, u, "Changed processing state", "document", d.id, state=d.status)
    evaluate(db, b, u)
    db.commit()
    return {"status": d.status}


@router.put("/documents/{identity}/correction", response_model=DocumentOut)
def correct(
    identity: str, data: Correction, u=Depends(current), db=Depends(db_session)
):
    staff(u)
    d, b = unlocked_doc(db, u, identity)
    if d.status in ("Queued", "Extracting"):
        fail("Wait for processing to finish", 409)
    if data.category not in setting(db, "categories", CATEGORIES) or any(
        k not in LABELS or len(v) > 500 for k, v in data.values.items()
    ):
        fail("Unknown category or extraction field", 422)
    prev = d.fields
    d.fields = {
        **d.fields,
        **{
            k: {
                "value": v,
                "source": "Manual officer correction",
                "confidence": None,
                "page": None,
                "quote": data.remarks,
                "validation": "Officer corrected",
            }
            for k, v in data.values.items()
        },
    }
    d.classification = {
        "category": data.category,
        "method": "Manual officer correction",
        "certainty": "Reviewed",
    }
    d.status = "Completed"
    d.error = ""
    audit(
        db,
        u,
        "Corrected evidence",
        "document",
        d.id,
        previous=prev,
        new=d.fields,
        remarks=data.remarks,
    )
    evaluate(db, b, u)
    db.commit()
    return row(d, ("storage_key", "pages"))
