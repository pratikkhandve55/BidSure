import os
import secrets
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import Request
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
MODE = os.getenv("BIDSURE_MODE", "demo")
if MODE not in {"demo", "live", "test"}:
    raise RuntimeError("Choose demo, test or live for BIDSURE_MODE")
DATA = Path(os.getenv("BIDSURE_DATA_DIR", ROOT / ".data")) / MODE
DATA.mkdir(parents=True, exist_ok=True)
DATABASE_URL = (
    os.getenv("DATABASE_URL") or f"sqlite:///{(DATA / 'workspace.db').as_posix()}"
)
SECRET = os.getenv("JWT_SECRET")
if not SECRET:
    if MODE == "live":
        raise RuntimeError("Set JWT_SECRET before starting the live workspace")
    secret_file = DATA / ".session-key"
    if not secret_file.exists():
        secret_file.write_text(secrets.token_hex(48))
    SECRET = secret_file.read_text().strip()
if len(SECRET) < 32:
    raise RuntimeError("JWT_SECRET must contain at least 32 characters")

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    connect_args=(
        {"check_same_thread": False, "timeout": 30}
        if DATABASE_URL.startswith("sqlite")
        else {}
    ),
)
if DATABASE_URL.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def configure_sqlite(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_mode=WAL")


Session = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def key(prefix):
    return f"{prefix}-{uuid4().hex[:10].upper()}"


def db_session(request: Request):
    with Session() as db:
        if engine.dialect.name == "sqlite" and request.method in {
            "POST",
            "PUT",
            "DELETE",
        }:
            db.execute(text("BEGIN IMMEDIATE"))
        yield db
