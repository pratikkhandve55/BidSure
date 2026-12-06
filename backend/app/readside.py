from collections import Counter
from datetime import timedelta
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import defer
from .contracts import WorkspaceOut
from . import verification
from .auth import current, public
from .db import MODE, db_session, now
from .models import (
    Audit,
    Bid,
    Decision,
    Document,
    Job,
    Notice,
    Organization,
    Report,
    Requirement,
    Result,
    Tender,
    User,
)
from .procurement import doc_access, visible_tender
from .rules import CATEGORIES, DEFAULT_WEIGHTS, setting
from .utils import access_bid, admin, fail, get, row, staff

router = APIRouter(tags=["Workspace"])


def bids_for(u):
    return (
        select(Bid).where(Bid.org_id == u.org_id)
        if u.role == "vendor"
        else select(Bid).where(Bid.status != "Draft")
    )


def tenders_for(u):
    return (
        select(Tender).where(Tender.status != "Draft")
        if u.role == "vendor"
        else select(Tender)
    )


def documents_for(u):
    return select(Document).where(
        Document.bid_id.in_(bids_for(u).with_only_columns(Bid.id))
        | (
            Document.bid_id.is_(None)
            & Document.tender_id.in_(tenders_for(u).with_only_columns(Tender.id))
        )
    )


def overview(db, u):
    ts = db.scalars(tenders_for(u).order_by(Tender.created_at.desc())).all()
    bs = db.scalars(
        bids_for(u).order_by(Bid.submitted_at.desc().nullslast(), Bid.created_at.desc())
    ).all()
    docs = db.scalars(
        documents_for(u)
        .options(defer(Document.pages), defer(Document.fields))
        .order_by(Document.created_at.desc())
    ).all()
    requirements = {}
    for r in db.scalars(
        select(Requirement).where(Requirement.tender_id.in_([t.id for t in ts]))
    ):
        requirements.setdefault(r.tender_id, []).append(row(r))
    orgs = {o.id: o.name for o in db.scalars(select(Organization))}
    titles = {t.id: t.title for t in ts}
    bids = [
        {
            **row(b, ("declaration",)),
            "vendor": orgs[b.org_id],
            "tender": titles.get(b.tender_id, ""),
        }
        for b in bs
    ]
    vendors = {b["id"]: b["vendor"] for b in bids}
    documents = [
        {
            **row(d, ("storage_key", "pages", "fields")),
            "vendor": vendors.get(d.bid_id, ""),
            "tender": titles.get(d.tender_id, ""),
        }
        for d in docs
    ]
    notices = [
        row(n)
        for n in db.scalars(
            select(Notice)
            .where(Notice.user_id == u.id)
            .order_by(Notice.created_at.desc())
            .limit(200)
        )
    ]
    policy = setting(
        db, "policy", {"upload_mb": 12, "reminder_days": 3, "audit_downloads": True}
    )
    deadlines = [
        t
        for t in ts
        if t.status == "Published"
        and now() < t.deadline <= now() + timedelta(days=policy["reminder_days"])
    ]
    for t in deadlines:
        if u.preferences.get("notifications", True) and not any(
            n["title"] == "Tender closing soon" and n["route"] == "/tenders/" + t.id
            for n in notices
        ):
            n = Notice(
                user_id=u.id,
                title="Tender closing soon",
                message=t.title,
                route="/tenders/" + t.id,
            )
            db.add(n)
            db.flush()
            notices.insert(0, row(n))
    db.commit()
    audits = select(Audit)
    if u.role == "vendor":
        audits = audits.where(Audit.actor_id == u.id)
    activity = [
        row(a) for a in db.scalars(audits.order_by(Audit.created_at.desc()).limit(150))
    ]
    history = db.scalars(
        select(Decision).where(Decision.bid_id.in_([b.id for b in bs]))
    ).all()
    days = []
    for offset in range(83, -1, -1):
        day = (now() - timedelta(days=offset)).date()
        days.append(
            {
                "date": str(day),
                "received": sum(
                    b.submitted_at is not None and b.submitted_at.date() == day
                    for b in bs
                ),
                "evaluated": sum(
                    d.created_at.date() == day and d.status in ("Approved", "Rejected")
                    for d in history
                ),
            }
        )
    counts = Counter(b.compliance for b in bs if b.submitted_at)
    status = Counter(b.status for b in bs)
    metrics = {
        "active": sum(
            t.status == "Published" and t.deadline > now() and t.opens <= now()
            for t in ts
        ),
        "bids": sum(b.submitted_at is not None for b in bs),
        "pending": sum(
            b.submitted_at is not None and b.status not in ("Approved", "Rejected")
            for b in bs
        ),
        "compliant": counts["Compliant"],
        "manual": counts["Manual review"],
        "noncompliant": counts["Non-compliant"],
        "processing": sum(d.status in ("Queued", "Extracting") for d in docs),
        "drafts": status["Draft"],
        "clarifications": status["Clarification requested"]
        + status["Additional documents requested"],
    }
    if u.role == "admin":
        jobs = db.scalars(select(Job)).all()
        metrics.update(
            users=len(db.scalars(select(User.id)).all()),
            organizations=len(orgs),
            jobs=len(jobs),
            failed=sum(j.state == "Failed" for j in jobs),
            completed=sum(j.state == "Completed" for j in jobs),
        )
    reports = db.scalars(
        select(Report).where(Report.owner_id == u.id).order_by(Report.created_at.desc())
    ).all()
    return {
        "mode": MODE,
        "policy": policy,
        "user": public(u),
        "organization": row(get(db, Organization, u.org_id)),
        "metrics": metrics,
        "tenders": [{**row(t), "requirements": requirements.get(t.id, [])} for t in ts],
        "bids": bids,
        "documents": documents,
        "activity": activity,
        "notifications": notices,
        "reports": [row(r, ("storage_key",)) for r in reports],
        "series": days,
        "distribution": counts,
        "statuses": status,
        "categories": setting(db, "categories", CATEGORIES),
        "sources": setting(db, "sources", {}),
        "risk_weights": setting(db, "risk_weights", DEFAULT_WEIGHTS),
        "supplier_weights": setting(db, "supplier_weights", {}),
        "connected_sources": (
            sorted(verification.provider.categories) if verification.provider else []
        ),
    }


@router.get("/workspace", response_model=WorkspaceOut)
def workspace(u=Depends(current), db=Depends(db_session)):
    return overview(db, u)


@router.get("/tenders/{identity}")
def tender_detail(identity: str, u=Depends(current), db=Depends(db_session)):
    t = visible_tender(db, u, identity)
    reqs = db.scalars(
        select(Requirement).where(Requirement.tender_id == identity)
    ).all()
    return {
        **row(t),
        "requirements": [row(r) for r in reqs],
        "attachments": [
            row(d, ("storage_key", "pages"))
            for d in db.scalars(
                select(Document).where(
                    Document.tender_id == identity, Document.bid_id == None
                )
            )
        ],
    }


@router.get("/bids/{identity}")
def bid_detail(identity: str, u=Depends(current), db=Depends(db_session)):
    b = access_bid(db, u, identity)
    results = db.scalars(select(Result).where(Result.bid_id == b.id)).all()
    decisions = db.scalars(
        select(Decision)
        .where(Decision.bid_id == b.id)
        .order_by(Decision.created_at.desc())
    ).all()
    if u.role == "vendor":
        decisions = [
            d
            for d in decisions
            if d.status
            in (
                "Approved",
                "Rejected",
                "Clarification requested",
                "Additional documents requested",
            )
        ]
    return {
        **row(b),
        "vendor": get(db, Organization, b.org_id).name,
        "tender": tender_detail(b.tender_id, u, db),
        "results": [
            {
                **row(r, ("reviewed_by", "remarks") if u.role == "vendor" else ()),
                "name": get(db, Requirement, r.requirement_id).name,
                "mandatory": get(db, Requirement, r.requirement_id).mandatory,
            }
            for r in results
        ],
        "documents": [
            row(d, ("storage_key", "pages"))
            for d in db.scalars(select(Document).where(Document.bid_id == b.id))
        ],
        "decisions": [
            {
                **row(d, ("evidence", "officer_id") if u.role == "vendor" else ()),
                "officer": (
                    "Procurement office"
                    if u.role == "vendor"
                    else get(db, User, d.officer_id).name
                ),
            }
            for d in decisions
        ],
    }


@router.get("/documents/{identity}")
def document_detail(identity: str, u=Depends(current), db=Depends(db_session)):
    d = doc_access(db, u, identity)
    return {
        **row(d, ("storage_key",)),
        "jobs": [
            row(j)
            for j in db.scalars(
                select(Job)
                .where(Job.document_id == d.id)
                .order_by(Job.created_at.desc())
            )
        ],
    }


@router.get("/suppliers/{tender_id}")
def suppliers(tender_id: str, u=Depends(current), db=Depends(db_session)):
    staff(u)
    get(db, Tender, tender_id)
    items = []
    for b in db.scalars(bids_for(u).where(Bid.tender_id == tender_id)):
        results = db.scalars(select(Result).where(Result.bid_id == b.id)).all()
        items.append(
            {
                **row(b),
                "vendor": get(db, Organization, b.org_id).name,
                "missing": sum(r.status == "Missing document" for r in results),
                "verified": sum(r.status == "Compliant" for r in results),
                "total": len(results),
                "criteria": {
                    r.evidence.get("rule", r.requirement_id): r.status for r in results
                },
            }
        )
    order = {"Compliant": 0, "Manual review": 1, "Non-compliant": 2}
    return sorted(
        items,
        key=lambda x: (
            order.get(x["compliance"], 3),
            -x["optional_score"],
            x["risk_score"],
            x["vendor"],
        ),
    )


@router.get("/users")
def users(u=Depends(current), db=Depends(db_session)):
    admin(u)
    return [
        {**public(v), "organization": get(db, Organization, v.org_id).name}
        for v in db.scalars(select(User).order_by(User.name))
    ]


@router.get("/organizations")
def organizations(u=Depends(current), db=Depends(db_session)):
    admin(u)
    return [
        row(o) for o in db.scalars(select(Organization).order_by(Organization.name))
    ]


@router.get("/{resource}")
def collection(
    resource: str,
    q: str = "",
    status: str = "",
    sort: str = "created_at",
    descending: bool = True,
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=250),
    u=Depends(current),
    db=Depends(db_session),
):
    if resource not in {
        "tenders",
        "bids",
        "documents",
        "classification",
        "ocr",
        "compliance",
        "risk",
        "decisions",
        "notifications",
        "reports",
        "audit",
        "requirements",
        "verification",
    }:
        fail("Resource not found", 404)
    if resource == "audit":
        staff(u)
        from sqlalchemy import func, or_

        stmt = select(Audit)
        if q:
            stmt = stmt.where(
                or_(
                    Audit.action.ilike("%" + q + "%"),
                    Audit.entity_id.ilike("%" + q + "%"),
                    Audit.actor_id.ilike("%" + q + "%"),
                )
            )
        column = (
            getattr(Audit, sort, None)
            if sort in ("created_at", "action", "actor_id", "entity_id", "id")
            else Audit.created_at
        )
        total = db.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = db.scalars(
            stmt.order_by(column.desc() if descending else column.asc(), Audit.id)
            .offset(offset)
            .limit(limit)
        ).all()
        return {
            "total": total,
            "items": [row(r) for r in rows],
            "offset": offset,
            "limit": limit,
        }
    if resource == "verification":
        return {
            "items": setting(db, "sources", {}),
            "connected": (
                sorted(verification.provider.categories)
                if verification.provider
                else []
            ),
        }
    if resource in (
        "tenders",
        "bids",
        "documents",
        "notifications",
        "reports",
        "audit",
        "classification",
        "ocr",
    ):
        k = {
            "audit": "activity",
            "classification": "documents",
            "ocr": "documents",
        }.get(resource, resource)
        data = overview(db, u)[k]
    elif resource == "requirements":
        data = [
            row(r)
            for r in db.scalars(
                select(Requirement).where(
                    Requirement.tender_id.in_(
                        tenders_for(u).with_only_columns(Tender.id)
                    )
                )
            )
        ]
    elif resource == "decisions":
        staff(u)
        data = [row(d) for d in db.scalars(select(Decision))]
    elif resource == "compliance":
        data = [
            row(r, ("reviewed_by", "remarks") if u.role == "vendor" else ())
            for r in db.scalars(
                select(Result).where(
                    Result.bid_id.in_(bids_for(u).with_only_columns(Bid.id))
                )
            )
        ]
    else:
        data = [
            {
                "id": b.id,
                "risk": b.risk,
                "score": b.risk_score,
                "indicators": b.indicators,
            }
            for b in db.scalars(bids_for(u))
        ]
    data = [
        v
        for v in data
        if (not q or any(q.casefold() in str(a).casefold() for a in v.values()))
        and (not status or v.get("status") == status)
    ]
    data.sort(key=lambda v: str(v.get(sort) or ""), reverse=descending)
    return {
        "total": len(data),
        "items": data[offset : offset + limit],
        "offset": offset,
        "limit": limit,
    }
