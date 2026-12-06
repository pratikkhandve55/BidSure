import os
import sys
import tempfile
from pathlib import Path

# Keep the user's configured database and evidence store outside the test process.
test_root = tempfile.TemporaryDirectory(prefix="bidsure-test-")
os.environ["BIDSURE_DATA_DIR"] = test_root.name
os.environ["BIDSURE_MODE"] = "test"
os.environ["DATABASE_URL"] = (
    os.getenv("BIDSURE_TEST_DATABASE")
    or "sqlite:///" + (Path(test_root.name) / "test.sqlite").as_posix()
)
os.environ["JWT_SECRET"] = "temporary-test-session-key-for-isolated-tests"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.db import Session, engine
from app.models import Organization, User
from app.auth import hasher


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        with Session() as db:
            org = Organization(name="Procurement QA")
            db.add(org)
            db.flush()
            for role in ["officer", "admin"]:
                db.add(
                    User(
                        name=role.title(),
                        email=role + "@test.local",
                        role=role,
                        org_id=org.id,
                        password_hash=hasher.hash("Test-password-123"),
                    )
                )
            db.commit()
        yield c
    engine.dispose()
    test_root.cleanup()
