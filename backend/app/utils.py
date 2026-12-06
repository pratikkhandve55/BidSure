from fastapi import HTTPException
from sqlalchemy import select
from .db import now
from .models import Audit, Bid, Notice, User


def fail(message, status=400):
    raise HTTPException(status, message)


def get(db, cls, identity, *, lock=False):
    item = db.get(cls, identity, with_for_update=True, populate_existing=True) if lock else db.get(cls, identity)
    if item is None:
        fail("Record not found", 404)
    return item


def row(item, omit=()):
    return {
        c.name: getattr(item, c.name)
        for c in item.__table__.columns
        if c.name not in omit
    }


def audit(db, actor, action, entity, identity, **details):
    db.add(
        Audit(
            actor_id=actor.id if isinstance(actor, User) else actor,
            action=action,
            entity=entity,
            entity_id=identity,
            details=details,
        )
    )


def notify(db, users, title, message, route):
    for user in users:
        if user.active and user.preferences.get("notifications", True):
            db.add(Notice(user_id=user.id, title=title, message=message, route=route))


def audience(db, bid):
    return db.scalars(select(User).where(User.org_id == bid.org_id)).all()


def staff(user):
    if user.role not in ("officer", "admin"):
        fail("Procurement staff access required", 403)


def admin(user):
    if user.role != "admin":
        fail("Administrator access required", 403)


def access_bid(db, user, identity, lock=False):
    query = select(Bid).where(Bid.id == identity)
    if lock:
        query = query.with_for_update()
    bid = db.scalar(query)
    if (
        not bid
        or (user.role == "vendor" and user.org_id != bid.org_id)
        or (user.role != "vendor" and bid.status == "Draft")
    ):
        fail("Bid not found", 404)
    return bid


def editable(bid):
    if bid.status not in (
        "Draft",
        "Clarification requested",
        "Additional documents requested",
    ):
        fail("This bid is locked for review", 409)


def tender_open(t):
    return t.status == "Published" and t.opens <= now() < t.deadline
