from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy import select
from .contracts import ReportOut
from .auth import current
from .db import MODE, db_session
from .models import Audit, Bid, Document, Organization, Report, Result, Tender, User
from .readside import bid_detail, suppliers
from .rules import setting
from .report_templates import render_report
from .schemas import ReportIn
from .storage import storage
from .utils import audit, fail, get, notify, row, staff

router = APIRouter(tags=["Reports"])


@router.post("/reports", status_code=201, response_model=ReportOut)
def generate(data: ReportIn, u=Depends(current), db=Depends(db_session)):
    scope = data.scope_id
    kind = data.kind
    sections = []
    if kind == "Audit log":
        staff(u)
        events = db.scalars(select(Audit).order_by(Audit.created_at.desc())).all()
        sections = [
            (
                "Audit history",
                [
                    (
                        str(e.created_at),
                        f"{e.action} | {e.entity_id} | {e.actor_id or 'System'} | {e.details}",
                    )
                    for e in events
                ],
            )
        ]
    elif kind in ("Supplier comparison", "Tender evaluation"):
        staff(u)
        t = get(db, Tender, scope)
        rankings = suppliers(scope, u, db)
        sections = [
            (
                "Tender",
                [
                    ("Tender ID", t.id),
                    ("Title", t.title),
                    ("Organization", t.organization),
                    ("Deadline", str(t.deadline)),
                ],
            )
        ]
        for b in rankings:
            sections.append(
                (
                    b["vendor"],
                    [
                        ("Bid ID", b["id"]),
                        ("Mandatory compliance", b["compliance"]),
                        ("Optional score", str(b["optional_score"])),
                        (
                            "Evidence",
                            f'{b["verified"]} of {b["total"]} requirements satisfied',
                        ),
                        ("Risk", b["risk"]),
                        ("Decision state", b["status"]),
                        *list(b["criteria"].items()),
                    ],
                )
            )
            detail = bid_detail(b["id"], u, db)
            for finding in detail["results"]:
                sections.append(
                    (
                        finding["name"],
                        [
                            ("Supplier", b["vendor"]),
                            (
                                "Document ID",
                                finding["document_id"] or "No supporting document",
                            ),
                            ("Verification basis", finding["source"]),
                            ("Finding", finding["explanation"]),
                        ],
                    )
                )
            if detail["decisions"]:
                sections.append(
                    (
                        "Officer review",
                        [
                            (d["status"], d["officer"] + " | " + d["remarks"])
                            for d in detail["decisions"]
                        ],
                    )
                )
    else:
        b = bid_detail(scope, u, db)
        sections = [
            (
                "Bid identification",
                [
                    ("Tender", b["tender"]["title"]),
                    ("Tender ID", b["tender_id"]),
                    ("Bid ID", b["id"]),
                    ("Supplier", b["vendor"]),
                    ("Workflow status", b["status"]),
                    ("Mandatory compliance", b["compliance"]),
                    ("Risk level", b["risk"]),
                ],
            )
        ]
        if kind == "Vendor verification":
            sections.append(
                ("Submitted organization declaration", list(b["declaration"].items()))
            )
        if kind == "Risk assessment":
            sections.append(
                (
                    "Risk assessment basis",
                    [
                        ("Risk points", str(b["risk_score"])),
                        ("Level", b["risk"]),
                        *[
                            (
                                i["status"],
                                f'{i["points"]} points | {i["requirement"]} | {i["reason"]} | {i["document_id"] or "No document"}',
                            )
                            for i in b["indicators"]
                        ],
                    ],
                )
            )
        for d in b["documents"]:
            if d["current"]:
                sections.append(
                    (
                        d["name"],
                        [
                            ("Document", d["id"]),
                            ("Processing", d["status"]),
                            ("Extraction", d["source"] or "Unavailable"),
                            *[
                                (
                                    k,
                                    str(f["value"])
                                    + " | "
                                    + str(f.get("source", ""))
                                    + " | page "
                                    + str(f.get("page") or "unassigned"),
                                )
                                for k, f in d["fields"].items()
                            ],
                        ],
                    )
                )
        for r in b["results"]:
            if kind == "Missing documents" and r["status"] != "Missing document":
                continue
            sections.append(
                (
                    r["name"],
                    [
                        ("Result", r["status"]),
                        ("Method", r["source"]),
                        ("Explanation", r["explanation"]),
                        ("Evidence reference", r["document_id"] or "No document"),
                        (
                            "External source record",
                            str(
                                r["evidence"].get("registry")
                                or "No external response used"
                            ),
                        ),
                        ("Expected conditions", str(r["evidence"].get("expected", {}))),
                        ("Evaluated", str(r["created_at"])),
                    ],
                )
            )
        sections.append(
            (
                "Risk indicators",
                [(i["requirement"], i["reason"]) for i in b["indicators"]]
                or [("Findings", "No outstanding risk indicators")],
            )
        )
        sections.append(
            (
                "Review history",
                [
                    (
                        d["status"],
                        f'{d["officer"]} | {d["created_at"]} | {d["remarks"]}',
                    )
                    for d in b["decisions"]
                ]
                or [("Decision", "Awaiting officer decision")],
            )
        )
    content = render_report(kind + " report", sections, data.fmt, demo=MODE == "demo")
    r = Report(
        owner_id=u.id,
        title=kind + " report",
        scope_id=scope,
        fmt=data.fmt,
        storage_key=storage.put(content),
    )
    db.add(r)
    db.flush()
    audit(db, u, "Generated report", "report", r.id, kind=kind, scope=scope)
    notify(db, [u], "Report available", r.title, "/reports")
    db.commit()
    return row(r, ("storage_key",))


@router.get("/reports/{identity}/file")
def download_report(identity: str, u=Depends(current), db=Depends(db_session)):
    r = get(db, Report, identity)
    if r.owner_id != u.id:
        fail("Report not found", 404)
    if setting(db, "policy", {}).get("audit_downloads", True):
        audit(db, u, "Downloaded report", "report", r.id)
        db.commit()
    return FileResponse(
        storage.path(r.storage_key),
        media_type="application/pdf" if r.fmt == "pdf" else "text/csv",
        filename=r.title + "-" + r.id + "." + r.fmt,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
