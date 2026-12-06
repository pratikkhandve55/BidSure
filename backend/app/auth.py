import hashlib
import os
import secrets
import smtplib
from datetime import timedelta
from email.message import EmailMessage

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select

from .contracts import SessionOut
from .db import MODE, SECRET, db_session, now
from .models import Organization, Token, User
from .utils import audit, fail, row

router = APIRouter(prefix="/auth", tags=["Identity"])
hasher = PasswordHasher()


class Credentials(BaseModel):
    email: str = Field(max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    password: str = Field(min_length=1, max_length=200)

    @field_validator("email")
    @classmethod
    def email_case(cls, v):
        return v.strip().lower()


class Register(Credentials):
    name: str = Field(min_length=2, max_length=120)
    organization: str = Field(min_length=2, max_length=180)
    password: str = Field(min_length=10, max_length=200)


class Refresh(BaseModel):
    refresh_token: str = Field(min_length=32, max_length=200)


class ResetRequest(BaseModel):
    email: str = Field(max_length=254)


class Reset(BaseModel):
    token: str = Field(max_length=200)
    password: str = Field(min_length=10, max_length=200)


def public(u):
    return row(u, ("password_hash", "session_version"))


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def issue(db, user, purpose, minutes):
    value = secrets.token_urlsafe(48)
    db.add(
        Token(
            id=digest(value),
            user_id=user.id,
            purpose=purpose,
            expires=now() + timedelta(minutes=minutes),
        )
    )
    return value


def tokens(db, user):
    from datetime import timezone

    access = jwt.encode(
        {
            "sub": user.id,
            "ver": user.session_version,
            "exp": (now() + timedelta(minutes=25)).replace(tzinfo=timezone.utc),
            "iss": "bidsure-" + MODE,
        },
        SECRET,
        algorithm="HS256",
    )
    return {
        "access_token": access,
        "refresh_token": issue(db, user, "refresh", 60 * 24 * 7),
        "user": public(user),
    }


def current(authorization: str = Header(default=""), db=Depends(db_session)):
    try:
        claims = jwt.decode(
            authorization.removeprefix("Bearer "),
            SECRET,
            algorithms=["HS256"],
            issuer="bidsure-" + MODE,
        )
        u = db.get(User, claims["sub"])
        if u and u.active and u.session_version == claims["ver"]:
            return u
    except (jwt.InvalidTokenError, KeyError):
        pass
    fail("Please sign in to continue", 401)


def login_result(db, u):
    result = tokens(db, u)
    audit(db, u, "Signed in", "user", u.id)
    db.commit()
    return result


@router.post("/login", response_model=SessionOut)
def login(data: Credentials, db=Depends(db_session)):
    u = db.scalar(select(User).where(User.email == data.email))
    if u and u.active:
        try:
            if hasher.verify(u.password_hash, data.password):
                return login_result(db, u)
        except VerificationError:
            pass
    fail("Email or password is incorrect", 401)


@router.post("/register", status_code=201, response_model=SessionOut)
def register(data: Register, db=Depends(db_session)):
    if db.scalar(select(User.id).where(User.email == data.email)):
        fail("Email already registered", 409)
    org = Organization(name=data.organization)
    db.add(org)
    db.flush()
    u = User(
        name=data.name,
        email=data.email,
        role="vendor",
        org_id=org.id,
        password_hash=hasher.hash(data.password),
    )
    db.add(u)
    db.flush()
    audit(db, u, "Registered vendor", "organization", org.id)
    return login_result(db, u)


@router.post("/demo/{role}", response_model=SessionOut)
def demo(role: str, db=Depends(db_session)):
    if MODE != "demo" or role not in ("officer", "vendor", "admin"):
        fail("Demo account unavailable", 404)
    u = db.scalar(
        select(User).where(
            User.email == role + "@bidsure.demo", User.active == True, User.role == role
        )
    )
    if not u:
        fail("Demo account unavailable", 404)
    return login_result(db, u)


def consume(db, value, purpose):
    ident = digest(value)
    token = db.get(Token, ident)
    if not token or token.purpose != purpose or token.expires <= now():
        fail("Session or reset link has expired", 401)
    if db.execute(delete(Token).where(Token.id == ident)).rowcount != 1:
        fail("Token already used", 401)
    return db.get(User, token.user_id)


@router.post("/refresh", response_model=SessionOut)
def refresh(data: Refresh, db=Depends(db_session)):
    u = consume(db, data.refresh_token, "refresh")
    if not u.active:
        fail("Account is disabled", 401)
    out = tokens(db, u)
    db.commit()
    return out


@router.post("/logout")
def logout(data: Refresh, user=Depends(current), db=Depends(db_session)):
    db.execute(
        delete(Token).where(
            Token.id == digest(data.refresh_token), Token.user_id == user.id
        )
    )
    user.session_version += 1
    db.commit()
    return {"ok": True}


@router.post("/forgot")
def forgot(data: ResetRequest, db=Depends(db_session)):
    if MODE == "live" and not os.getenv("SMTP_HOST"):
        fail("Password reset delivery is unavailable. Contact your administrator.", 503)
    u = db.scalar(
        select(User).where(User.email == data.email.lower(), User.active == True)
    )
    if u:
        value = issue(db, u, "reset", 20)
        if os.getenv("SMTP_HOST"):
            msg = EmailMessage()
            msg["From"] = os.environ["SMTP_FROM"]
            msg["To"] = u.email
            msg["Subject"] = "Reset your BidSure password"
            msg.set_content(
                os.getenv("PUBLIC_APP_URL", "http://127.0.0.1:5173")
                + "/reset?token="
                + value
            )
            with smtplib.SMTP(
                os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "587")), timeout=10
            ) as client:
                client.starttls()
                if os.getenv("SMTP_USER"):
                    client.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
                client.send_message(msg)
        elif MODE == "demo" and u.email in {
            r + "@bidsure.demo" for r in ("admin", "officer", "vendor")
        }:
            db.commit()
            return {"message": "Local demonstration reset link", "demo_token": value}
        elif MODE == "live":
            fail(
                "Password reset delivery is unavailable. Contact your administrator.",
                503,
            )
    db.commit()
    return {
        "message": "If your account is registered, check your email for a reset link."
    }


@router.post("/reset")
def reset(data: Reset, db=Depends(db_session)):
    u = consume(db, data.token, "reset")
    u.password_hash = hasher.hash(data.password)
    u.session_version += 1
    db.execute(delete(Token).where(Token.user_id == u.id))
    audit(db, u, "Reset password", "user", u.id)
    db.commit()
    return {"ok": True}
