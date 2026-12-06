"""Interactive first administrator setup for a live database."""

import getpass
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from .auth import Register, hasher
from .db import MODE, ROOT, Session
from .models import Organization, User
from .seed import seed

if __name__ == "__main__":
    if MODE != "live":
        raise SystemExit("Select BIDSURE_MODE=live first")
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    with Session() as db:
        seed(db)
        if db.scalar(select(User.id).where(User.role == "admin")):
            raise SystemExit("An administrator already exists")
        data = Register(
            email=input("Email: "),
            name=input("Name: "),
            organization=input("Organization: "),
            password=getpass.getpass("Password (10+ characters): "),
        )
        o = Organization(name=data.organization)
        db.add(o)
        db.flush()
        db.add(
            User(
                email=data.email,
                name=data.name,
                org_id=o.id,
                role="admin",
                password_hash=hasher.hash(data.password),
            )
        )
        db.commit()
