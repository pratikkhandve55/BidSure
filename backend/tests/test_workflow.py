from datetime import timedelta
from csv import reader
from io import StringIO
from uuid import uuid4
import pytest
import pymupdf
from app.db import now
from app.demo_assets import make_evidence
from app.processing import extract_pages, extract_fields, classifier
from app.report_templates import render_report

P = "/api/v1"
PW = "Test-password-123"
PAN = "DEMOP1234A"
GST = "27DEMOP1234A1Z5"


def headers(token):
    return {"Authorization": "Bearer " + token}


def login(c, role):
    return headers(
        c.post(
            P + "/auth/login", json={"email": role + "@test.local", "password": PW}
        ).json()["access_token"]
    )


def vendor(c):
    email = uuid4().hex + "@test.local"
    r = c.post(
        P + "/auth/register",
        json={
            "email": email,
            "password": PW,
            "name": "Vendor Rep",
            "organization": "Sample Supplier",
        },
    )
    assert r.status_code == 201, r.text
    return headers(r.json()["access_token"])


def tender_body(reqs):
    return {
        "title": "Quality assurance tender",
        "organization": "Procurement QA",
        "department": "Engineering",
        "category": "Supplies",
        "opens": (now() - timedelta(days=1)).isoformat(),
        "deadline": (now() + timedelta(days=5)).isoformat(),
        "requirements": reqs,
    }


def req(category, **conditions):
    return {
        "name": category.upper() + " requirement",
        "category": category,
        "mandatory": True,
        "conditions": conditions,
    }


def create(c, staff, v, reqs):
    r = c.post(P + "/tenders", headers=staff, json=tender_body(reqs))
    assert r.status_code == 201, r.text
    t = r.json()["id"]
    assert c.post(P + f"/tenders/{t}/status/publish", headers=staff).is_success
    r = c.post(P + "/bids", headers=v, json={"tender_id": t})
    assert r.status_code == 201
    b = r.json()["id"]
    assert c.put(
        P + "/bids/" + b,
        headers=v,
        json={"declaration": {"name": "Sample Supplier", "pan": PAN, "gstin": GST}},
    ).is_success
    return t, b


def upload(c, v, b, category, scenario="standard"):
    data, mime, name = make_evidence(category, "Sample Supplier", PAN, GST, scenario)
    r = c.post(
        P + "/documents",
        headers=v,
        data={"category": category, "bid_id": b},
        files={"file": (name, data, mime)},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_authentication_rotation_and_authorization(client):
    c = client
    assert c.get(P + "/workspace").status_code == 401
    assert c.post(P + "/auth/demo/admin").status_code == 404
    assert (
        c.post(
            P + "/auth/login", json={"email": "officer@test.local", "password": "wrong"}
        ).status_code
        == 401
    )
    r = c.post(
        P + "/auth/login", json={"email": "officer@test.local", "password": PW}
    ).json()
    new = c.post(P + "/auth/refresh", json={"refresh_token": r["refresh_token"]})
    assert new.status_code == 200
    assert (
        c.post(
            P + "/auth/refresh", json={"refresh_token": r["refresh_token"]}
        ).status_code
        == 401
    )
    v = vendor(c)
    assert c.get(P + "/users", headers=v).status_code == 403
    assert c.post(P + "/tenders", headers=v, json=tender_body([])).status_code == 403
    rotated = new.json()
    assert c.post(
        P + "/auth/logout",
        headers=headers(rotated["access_token"]),
        json={"refresh_token": rotated["refresh_token"]},
    ).is_success
    assert (
        c.get(P + "/workspace", headers=headers(rotated["access_token"])).status_code
        == 401
    )


def test_full_procurement_lifecycle_and_export(client):
    c = client
    staff = login(c, "officer")
    v = vendor(c)
    other = vendor(c)
    t, b = create(
        c,
        staff,
        v,
        [
            req("gst"),
            req("pan"),
            req("technical", expiry=True),
            {
                **req("turnover", threshold=25000000, field="turnover"),
                "mandatory": False,
            },
        ],
    )
    assert c.get(P + "/tenders/" + t, headers=v).is_success
    assert c.get(P + "/bids/" + b, headers=other).status_code == 404
    assert c.get(P + "/bids/" + b, headers=staff).status_code == 404
    assert c.post(P + "/bids/" + b + "/submit", headers=v).status_code == 422
    assert c.get(P + "/bids/" + b, headers=v).json()["risk"] == "Critical"
    for category in ["gst", "pan", "technical", "turnover"]:
        d = upload(c, v, b, category)
    assert c.get(P + "/documents/" + d + "/file", headers=other).status_code == 404
    doc = c.get(P + "/documents/" + d, headers=v).json()
    assert (
        doc["status"] == "Completed"
        and doc["fields"]["turnover"]["value"] == "32000000"
    )
    assert (
        doc["classification"]["method"] == "Text keyword rules"
        and doc["source"] == "Embedded PDF text"
    )
    assert doc["jobs"][0]["state"] == "Completed"
    assert c.post(P + "/bids/" + b + "/submit", headers=v).is_success
    assert c.post(P + "/bids/" + b + "/submit", headers=v).status_code == 409
    summary = c.get(P + "/bids/" + b, headers=staff).json()
    assert (
        summary["compliance"] == "Compliant"
        and summary["risk"] == "Low"
        and summary["optional_score"] == 100
    )
    assert all(
        r["source"]
        in ("Document evidence and local rules", "Format and consistency only")
        for r in summary["results"]
    )
    compare = c.get(P + "/suppliers/" + t, headers=staff).json()
    assert compare[0]["id"] == b and compare[0]["verified"] == 4
    assert c.post(
        P + "/bids/" + b + "/decisions",
        headers=staff,
        json={"status": "Approved", "remarks": "Checked original evidence."},
    ).is_success
    assert (
        c.post(
            P + "/bids/" + b + "/decisions",
            headers=staff,
            json={"status": "Rejected", "remarks": "Change decision."},
        ).status_code
        == 409
    )
    assert (
        c.put(
            P + "/documents/" + d + "/correction",
            headers=staff,
            json={
                "category": "turnover",
                "remarks": "change value",
                "values": {"turnover": "0"},
            },
        ).status_code
        == 409
    )
    for kind, scope in [
        ("Bid compliance", b),
        ("Tender evaluation", t),
        ("Risk assessment", b),
        ("Vendor verification", b),
        ("Missing documents", b),
        ("Supplier comparison", t),
        ("Audit log", ""),
    ]:
        for fmt in ["pdf", "csv"]:
            r = c.post(
                P + "/reports",
                headers=staff,
                json={"kind": kind, "scope_id": scope, "fmt": fmt},
            )
            assert r.status_code == 201, r.text
            url = P + "/reports/" + r.json()["id"] + "/file"
            file = c.get(url, headers=staff)
            if fmt == "pdf":
                with pymupdf.open(stream=file.content) as pdf:
                    assert len(pdf) >= 1
            else:
                assert kind.lower() in file.content.decode("utf-8-sig").lower()
            assert c.get(url, headers=other).status_code == 404
    checks = c.get(P + "/audit?limit=250", headers=staff).json()["items"]
    assert {
        "Evaluated compliance",
        "Assessed risk",
        "Recorded officer decision",
        "Generated report",
    } <= {x["action"] for x in checks}
    assert c.get(P + "/workspace", headers=v).json()["notifications"]


@pytest.mark.parametrize(
    "cat,scenario,conditions,expected",
    [
        ("technical", "expired", {"expiry": True}, "Expired document"),
        ("gst", "mismatch", {}, "Mismatched information"),
        (
            "turnover",
            "standard",
            {"threshold": 50000000, "field": "turnover"},
            "Non-compliant",
        ),
        ("pan", "standard", {"method": "External registry"}, "Manual review required"),
        ("technical", "standard", {"manual": True}, "Manual review required"),
    ],
)
def test_findings_replacement_and_clarification(
    client, cat, scenario, conditions, expected
):
    c = client
    staff = login(c, "officer")
    v = vendor(c)
    t, b = create(c, staff, v, [req(cat, **conditions)])
    d = upload(c, v, b, cat, scenario)
    assert c.post(P + "/bids/" + b + "/submit", headers=v).is_success
    detail = c.get(P + "/bids/" + b, headers=staff).json()
    assert (
        detail["results"][0]["status"] == expected
        and detail["indicators"][0]["document_id"] == d
    )
    assert (
        c.post(
            P + "/bids/" + b + "/decisions",
            headers=staff,
            json={"status": "Approved", "remarks": "Attempted approval."},
        ).status_code
        == 409
    )
    assert c.post(
        P + "/bids/" + b + "/decisions",
        headers=staff,
        json={
            "status": "Clarification requested",
            "remarks": "Please submit updated evidence.",
        },
    ).is_success
    new = upload(c, v, b, cat)
    assert new != d
    assert c.get(P + "/documents/" + d, headers=v).json()["current"] is False
    assert c.post(P + "/bids/" + b + "/submit", headers=v).is_success
    result = c.get(P + "/bids/" + b, headers=staff).json()["results"][0]
    response = c.post(
        P + "/compliance/" + result["id"] + "/review",
        headers=staff,
        json={
            "status": "Compliant",
            "remarks": "Reviewed replacement evidence for this requirement.",
        },
    )
    assert (
        response.status_code == 200
        and response.json()["source"] == "Manual officer review"
    )
    assert c.get(P + "/bids/" + b, headers=staff).json()["compliance"] == "Compliant"


def test_corrupt_files_and_retryable_worker_failure(client, monkeypatch):
    c = client
    s = login(c, "officer")
    v = vendor(c)
    t, b = create(c, s, v, [req("pan")])
    for data, mime, status in [
        (b"broken", "application/pdf", 415),
        (b"%PDF-broken", "application/pdf", 415),
        (b"", "image/png", 413),
    ]:
        r = c.post(
            P + "/documents",
            headers=v,
            data={"category": "pan", "bid_id": b},
            files={"file": ("input.pdf", data, mime)},
        )
        assert r.status_code == status, r.text
    from app import processing

    with monkeypatch.context() as mp:

        def broken(*args):
            raise ValueError("OCR runtime unavailable")

        mp.setattr(processing, "extract_pages", broken)
        d = upload(c, v, b, "pan")
    assert c.get(P + "/documents/" + d, headers=v).json()["status"] == "Failed"
    assert c.post(P + "/documents/" + d + "/retry", headers=v).is_success
    r = c.get(P + "/documents/" + d, headers=v).json()
    assert r["status"] == "Completed" and len(r["jobs"]) == 2


def test_scanned_image_and_pdf_use_actual_tesseract(client):
    c = client
    s = login(c, "officer")
    v = vendor(c)
    t, b = create(c, s, v, [req("pan")])
    d = upload(c, v, b, "pan", "scan")
    r = c.get(P + "/documents/" + d, headers=v).json()
    assert "Tesseract" in r["source"] and r["fields"]["pan"]["value"] == PAN, r
    image, _, _ = make_evidence("pan", "Sample Supplier", PAN, GST, "scan")
    with pymupdf.open() as pdf:
        p = pdf.new_page()
        p.insert_image(p.rect, stream=image)
        pages = extract_pages(pdf.tobytes(), "application/pdf")
    assert "Tesseract" in pages[0]["source"] and PAN in pages[0]["text"]


def test_tender_lifecycle_and_admin_configuration(client):
    c = client
    s = login(c, "officer")
    a = login(c, "admin")
    v = vendor(c)
    body = tender_body([req("pan")])
    t = c.post(P + "/tenders", headers=s, json=body).json()["id"]
    assert c.get(P + "/tenders/" + t, headers=v).status_code == 404
    body["title"] = "Edited QA tender"
    assert c.put(P + "/tenders/" + t, headers=s, json=body).is_success
    assert c.delete(P + "/tenders/" + t, headers=s).is_success
    t, b = create(c, s, v, [req("pan")])
    assert c.put(P + "/tenders/" + t, headers=s, json=body).status_code == 409
    for action in ["close", "archive"]:
        assert c.post(P + "/tenders/" + t + "/status/" + action, headers=s).is_success
    assert c.post(P + "/bids/" + b + "/submit", headers=v).status_code == 409
    assert (
        c.put(
            P + "/admin/settings/risk_weights",
            headers=v,
            json={"values": {"Missing document": 80}},
        ).status_code
        == 403
    )
    assert c.put(
        P + "/admin/settings/risk_weights",
        headers=a,
        json={"values": {"Missing document": 80}},
    ).is_success
    assert c.get(P + "/users", headers=a).is_success
    assert (
        c.post(
            P + "/admin/reset-demo", headers=a, json={"confirmation": "RESET DEMO"}
        ).status_code
        == 409
    )
    assert c.get("/api/openapi.json").is_success


def test_csv_formula_safety():
    out = render_report(
        "Test", [("Evidence", [("Case", "=1+1")])], "csv", demo=True
    ).decode("utf-8-sig")
    assert any("'=1+1" in r for r in reader(StringIO(out)))
