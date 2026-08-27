"""
DynamoDB access layer.

Single-table design: partition key groups everything by carrier so a
carrier's invoice history (used by the velocity and amount-anomaly checks)
is a single fast query instead of a table scan.

  pk = "CARRIER#<carrier_id>"
  sk = "INVOICE#<invoice_id>"
"""

from __future__ import annotations

import os
from decimal import Decimal
from typing import Any, List, Optional

import boto3
from boto3.dynamodb.conditions import Key

from .models import Decision, Invoice

TABLE_NAME = os.getenv("INVOICE_TABLE_NAME", "tank-invoice-guard")

# Optional: point at DynamoDB Local (e.g. http://localhost:8000) for a
# fully offline run with no AWS account needed. Unset in real deployments,
# where boto3 talks to real AWS using the Lambda's IAM role.
DYNAMODB_ENDPOINT_URL = os.getenv("DYNAMODB_ENDPOINT_URL")


def _table():
    kwargs = {"endpoint_url": DYNAMODB_ENDPOINT_URL} if DYNAMODB_ENDPOINT_URL else {}
    dynamodb = boto3.resource("dynamodb", **kwargs)
    return dynamodb.Table(TABLE_NAME)


def _to_dynamodb_types(value: Any) -> Any:
    """DynamoDB's boto3 resource API rejects native floats; it wants Decimal."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: _to_dynamodb_types(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_to_dynamodb_types(v) for v in value]
    return value


def _from_dynamodb_types(value: Any) -> Any:
    """Reverse of the above, so Pydantic sees plain floats again."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {k: _from_dynamodb_types(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_from_dynamodb_types(v) for v in value]
    return value


def save_invoice_and_decision(invoice: Invoice, decision: Decision) -> None:
    table = _table()
    item = {
        "pk": f"CARRIER#{invoice.carrier_id}",
        "sk": f"INVOICE#{invoice.invoice_id}",
        **invoice.model_dump(),
        "decision": decision.model_dump(),
    }
    table.put_item(Item=_to_dynamodb_types(item))


def get_carrier_history(carrier_id: str) -> List[Invoice]:
    table = _table()
    resp = table.query(KeyConditionExpression=Key("pk").eq(f"CARRIER#{carrier_id}"))
    invoice_fields = set(Invoice.model_fields)
    return [
        Invoice(
            **{
                k: _from_dynamodb_types(v)
                for k, v in item.items()
                if k in invoice_fields
            }
        )
        for item in resp.get("Items", [])
    ]


def get_invoice(carrier_id: str, invoice_id: str) -> Optional[dict]:
    table = _table()
    resp = table.get_item(
        Key={"pk": f"CARRIER#{carrier_id}", "sk": f"INVOICE#{invoice_id}"}
    )
    item = resp.get("Item")
    return _from_dynamodb_types(item) if item else None


def list_all_invoices(limit: int = 50) -> List[dict]:
    table = _table()
    resp = table.scan(Limit=limit)
    return [_from_dynamodb_types(item) for item in resp.get("Items", [])]
