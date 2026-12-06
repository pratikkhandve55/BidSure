from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from .auth import current, public
from .db import MODE, db_session
from .models import Bid, Config, Job, Notice, Organization, User
from .rules import CATEGORIES, DEFAULT_WEIGHTS, evaluate, setting
from .schemas import OrgIn, ProfileIn, UserIn
from .utils import admin, audit, fail, get, row

router = APIRouter(tags=["Administration"])


@router.put("/users/me/profile")
def profile(data: ProfileIn, u=Depends(current), db=Depends(db_session)):
    u.name = data.name
    u.preferences = {"notifications": data.notifications}
    audit(db, u, "Updated profile", "user", u.id)
    db.commit()
    return public(u)


@router.put("/organizations/{identity}")
def organization(
    identity: str, data: OrgIn, u=Depends(current), db=Depends(db_session)
):
    if u.org_id != identity:
        admin(u)
    org = get(db, Organization, identity)
    for k, v in data.model_dump().items():
        setattr(org, k, v)
    audit(db, u, "Updated organization", "organization", org.id)
    db.commit()
    return row(org)


@router.put("/users/{identity}")
def manage_user(
    identity: str, data: UserIn, u=Depends(current), db=Depends(db_session)
):
    admin(u)
    target = get(db, User, identity)
    if identity == u.id:
        fail("Use a different administrator to change your own access", 409)
    audit(
        db,
        u,
        "Updated user access",
        "user",
        identity,
        previous=target.role,
        new=data.role,
        active=data.active,
    )
    target.role = data.role
    target.active = data.active
    target.session_version += 1
    from .models import Token
    from sqlalchemy import delete

    db.execute(delete(Token).where(Token.user_id == identity))
    db.commit()
    return public(target)


@router.post("/notifications/{identity}/read")
def read_notice(identity: str, u=Depends(current), db=Depends(db_session)):
    items = db.scalars(
        select(Notice).where(Notice.user_id == u.id, Notice.read == False)
    ).all()
    for n in items:
        if identity == "all" or n.id == identity:
            n.read = True
    db.commit()
    return {"ok": True}


class SettingsIn(BaseModel):
    values: dict[str, str | float] = Field(max_length=100)


@router.put("/admin/settings/{name}")
def configure(name: str, data: SettingsIn, u=Depends(current), db=Depends(db_session)):
    admin(u)
    v = data.values
    if name in ("risk_weights", "supplier_weights"):
        valid = (
            DEFAULT_WEIGHTS
            if name == "risk_weights"
            else setting(db, "categories", CATEGORIES)
        )
        if any(
            k not in valid or not isinstance(n, (int, float)) or not 0 <= n <= 100
            for k, n in v.items()
        ):
            fail("Enter weights between 0 and 100", 422)
    elif name in ("categories", "sources"):
        if any(
            not k.strip() or not isinstance(n, str) or not 1 <= len(n) <= 200
            for k, n in v.items()
        ):
            fail("Enter category or source labels", 422)
    else:
        fail("Unknown configuration", 404)
    prev = setting(
        db,
        name,
        (
            CATEGORIES
            if name == "categories"
            else DEFAULT_WEIGHTS if name == "risk_weights" else {}
        ),
    )
    record = db.get(Config, name) or Config(id=name)
    record.value = {**prev, **v}
    db.add(record)
    db.flush()
    if name.endswith("weights"):
        for b in db.scalars(
            select(Bid).where(Bid.status.notin_(["Approved", "Rejected"]))
        ):
            evaluate(db, b, u)
    audit(
        db,
        u,
        "Updated system settings",
        "configuration",
        name,
        previous=prev,
        new=record.value,
    )
    db.commit()
    return record.value


class Confirm(BaseModel):
    confirmation: str


class SystemPolicy(BaseModel):
    upload_mb: int = Field(12, ge=1, le=12)
    reminder_days: int = Field(3, ge=1, le=30)
    audit_downloads: bool = True


@router.put("/admin/policy")
def policy(data: SystemPolicy, u=Depends(current), db=Depends(db_session)):
    admin(u)
    record = db.get(Config, "policy") or Config(id="policy")
    audit(
        db,
        u,
        "Updated workspace policy",
        "configuration",
        "policy",
        previous=record.value or {},
        new=data.model_dump(),
    )
    record.value = data.model_dump()
    db.add(record)
    db.commit()
    return record.value


class Announcement(BaseModel):
    title: str = Field(min_length=3, max_length=180)
    message: str = Field(min_length=3, max_length=2000)
    audience: str = Field(pattern="^(all|vendor|officer|admin)$")


@router.post("/admin/announcements", status_code=201)
def announce(data: Announcement, u=Depends(current), db=Depends(db_session)):
    from .utils import notify

    admin(u)
    stmt = select(User).where(User.active == True)
    if data.audience != "all":
        stmt = stmt.where(User.role == data.audience)
    notify(db, db.scalars(stmt), data.title, data.message, "/notifications")
    audit(
        db,
        u,
        "Published workspace notification",
        "notification",
        u.id,
        audience=data.audience,
        title=data.title,
    )
    db.commit()
    return {"ok": True}


@router.post("/admin/reset-demo")
def reset_demo(data: Confirm, u=Depends(current), db=Depends(db_session)):
    admin(u)
    if MODE != "demo" or data.confirmation != "RESET DEMO":
        fail("Demo reset requires explicit confirmation", 409)
    if db.scalar(select(Job.id).where(Job.state.in_(["Queued", "Extracting"]))):
        fail("Wait for active jobs to finish", 409)
    from .seed import reset_demo_data

    reset_demo_data(db)
    return {"ok": True}
