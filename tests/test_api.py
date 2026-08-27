import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws


def _create_table():
    client = boto3.client("dynamodb", region_name="us-east-1")
    client.create_table(
        TableName="test-invoice-table",
        KeySchema=[
            {"AttributeName": "pk", "KeyType": "HASH"},
            {"AttributeName": "sk", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "pk", "AttributeType": "S"},
            {"AttributeName": "sk", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )


@pytest.fixture
def client():
    with mock_aws():
        _create_table()
        # Imported inside the mock context so any module-level AWS calls
        # (there are none today, but this keeps the fixture safe if that
        # changes) also land against the mocked backend.
        from src.main import app

        yield TestClient(app)


def _payload(**overrides):
    base = dict(
        carrier_id="carrier-1",
        carrier_name="Rapid Cargo Group",
        invoice_number="INV-1001",
        load_number="LOAD-55",
        broker_name="Big Factor Co",
        amount=2157.00,
        bank_account_last4="4417",
        supporting_doc_text="Load LOAD-55 total due 2,157.00",
    )
    base.update(overrides)
    return base


def test_clean_invoice_gets_a_decision(client):
    resp = client.post("/invoices", json=_payload())
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] in ("instant_approve", "manual_review", "rejected")
    assert "invoice_id" in body


def test_missing_required_field_pushes_toward_review_or_rejection(client):
    resp = client.post("/invoices", json=_payload(broker_name=""))
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] != "instant_approve"
    codes = {flag["code"] for flag in body["flags"]}
    assert "missing_field" in codes


def test_duplicate_submission_is_flagged(client):
    first = client.post("/invoices", json=_payload())
    assert first.status_code == 200

    second = client.post("/invoices", json=_payload())
    body = second.json()
    codes = {flag["code"] for flag in body["flags"]}
    assert "duplicate_invoice" in codes
    assert body["status"] != "instant_approve"


def test_bank_account_change_after_first_invoice_is_flagged(client):
    first = client.post("/invoices", json=_payload())
    assert first.status_code == 200

    second = client.post(
        "/invoices",
        json=_payload(invoice_number="INV-1002", bank_account_last4="0000"),
    )
    body = second.json()
    codes = {flag["code"] for flag in body["flags"]}
    assert "bank_account_mismatch" in codes
    assert body["status"] == "rejected"


def test_fetch_invoice_after_submission(client):
    submit_resp = client.post("/invoices", json=_payload())
    invoice_id = submit_resp.json()["invoice_id"]

    fetch_resp = client.get(f"/invoices/carrier-1/{invoice_id}")
    assert fetch_resp.status_code == 200
    assert fetch_resp.json()["invoice_id"] == invoice_id


def test_fetch_unknown_invoice_returns_404(client):
    resp = client.get("/invoices/carrier-1/does-not-exist")
    assert resp.status_code == 404


def test_list_invoices(client):
    client.post("/invoices", json=_payload())
    client.post("/invoices", json=_payload(invoice_number="INV-1002"))

    resp = client.get("/invoices")
    assert resp.status_code == 200
    assert len(resp.json()) == 2
