from datetime import timedelta
from io import BytesIO
import httpx
import pytest
from sqlalchemy import select
from app import verification
from app.db import now, Session
from app.models import RegistryCheck
from app.providers import RegistryReply, authorized_get
from app.demo_assets import make_evidence
from app.processing import extract_fields, extract_pages
from test_workflow import P, login, vendor, create, req, upload


def test_external_adapter_contract_tracks_provenance(client, monkeypatch):
    calls = []

    class TestProvider:
        categories = {"pan"}

        def verify(self, category, identifier):
            calls.append((category, identifier))
            return RegistryReply(
                "confirmed",
                "Isolated test fixture",
                "fixture-001",
                "Controlled contract response",
            )

    monkeypatch.setattr(verification, "provider", TestProvider())
    s = login(client, "officer")
    v = vendor(client)
    _, b = create(client, s, v, [req("pan", method="External registry")])
    d = upload(client, v, b, "pan")
    r = client.get(P + "/bids/" + b, headers=v).json()["results"][0]
    assert r["evidence"]["registry"]["reference"] == "fixture-001"
    assert r["evidence"]["registry"]["requested"] and r["status"] == "Compliant"
    client.post(P + "/bids/" + b + "/submit", headers=v)
    assert len(calls) == 1
    with Session() as db:
        record = db.scalar(select(RegistryCheck).where(RegistryCheck.document_id == d))
        assert record.source == "Isolated test fixture" and record.attempted


def test_registry_transport_retry_and_tls():
    responses = iter([httpx.Response(503), httpx.Response(200, json={"fixture": True})])

    def handler(request):
        return next(responses)

    assert authorized_get(
        "https://fixture.invalid", transport=httpx.MockTransport(handler)
    ) == {"fixture": True}
    with pytest.raises(ValueError):
        authorized_get("http://fixture.invalid")


def test_low_confidence_and_normalization():
    data, mime, _ = make_evidence(
        "pan", "Aranya Technologies", "DEMOP2105A", "27DEMOP2105A1Z5", "low_quality"
    )
    pages = extract_pages(data, mime)
    fields = extract_fields(pages)
    assert "Tesseract" in pages[0]["source"]
    if "tesserocr" in pages[0]["source"]:
        assert any(
            f["confidence"] is not None and f["confidence"] < 0.7
            for f in fields.values()
        )
    text = "Turnover (INR): 3.2 crore\nExpiry date: 26/11/2030\nPAN:\nIssued at Pune"
    result = extract_fields(
        [{"text": text, "page": 1, "source": "Embedded PDF text", "confidence": None}]
    )
    assert (
        result["turnover"]["value"] == "32000000"
        and result["expiry_date"]["value"] == "2030-11-26"
    )
    assert "pan" not in result


def test_optional_score_and_applicability(client):
    s = login(client, "officer")
    v = vendor(client)
    requirements = [
        req("pan"),
        {**req("turnover"), "mandatory": False},
        req("technical", sector="Mining"),
        req("gst", effective=(now() + timedelta(days=20)).date().isoformat()),
    ]
    _, b = create(client, s, v, requirements)
    upload(client, v, b, "turnover")
    detail = client.get(P + "/bids/" + b, headers=v).json()
    assert len(detail["results"]) == 2 and detail["optional_score"] == 100
    assert detail["compliance"] == "Non-compliant"
    assert client.post(P + "/bids/" + b + "/submit", headers=v).status_code == 422


def test_workspace_policy_notifications_and_access_revocation(client):
    a = login(client, "admin")
    v = vendor(client)
    policy = {"upload_mb": 2, "reminder_days": 7, "audit_downloads": False}
    assert client.put(P + "/admin/policy", headers=v, json=policy).status_code == 403
    assert client.put(P + "/admin/policy", headers=a, json=policy).is_success
    assert client.post(
        P + "/admin/announcements",
        headers=a,
        json={
            "title": "Review window",
            "message": "Review the upcoming deadline.",
            "audience": "vendor",
        },
    ).is_success
    w = client.get(P + "/workspace", headers=v).json()
    assert w["policy"] == policy and any(
        n["title"] == "Review window" for n in w["notifications"]
    )
    assert client.post(P + "/notifications/all/read", headers=v).is_success
    assert all(
        n["read"]
        for n in client.get(P + "/workspace", headers=v).json()["notifications"]
    )
    assert client.put(
        P + "/users/" + w["user"]["id"],
        headers=a,
        json={"role": "vendor", "active": False},
    ).is_success
    assert client.get(P + "/workspace", headers=v).status_code == 401


def test_cancel_queued_job_and_recover_interrupted_job(client, monkeypatch):
    from app import procurement
    from app.main import app
    from fastapi.testclient import TestClient

    s = login(client, "officer")
    v = vendor(client)
    _, b = create(client, s, v, [req("pan")])
    with monkeypatch.context() as mp:
        mp.setattr(procurement, "process", lambda jid: None)
        d = upload(client, v, b, "pan")
        assert client.post(P + "/documents/" + d + "/cancel", headers=v).is_success
        assert (
            client.get(P + "/documents/" + d, headers=v).json()["status"] == "Cancelled"
        )
        assert client.post(P + "/documents/" + d + "/retry", headers=v).is_success
    with TestClient(app) as restarted:
        detail = restarted.get(P + "/documents/" + d, headers=v).json()
        assert detail["status"] == "Failed" and "interrupted" in detail["error"]
        assert restarted.post(P + "/documents/" + d + "/retry", headers=v).is_success
        assert (
            restarted.get(P + "/documents/" + d, headers=v).json()["status"]
            == "Completed"
        )
