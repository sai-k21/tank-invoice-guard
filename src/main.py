"""
Tank Invoice Guard
==================
A small invoice intake API that screens freight invoices for fraud
signals and cross-checks them against their supporting documents before
they'd ever reach a funding decision.

Runs as a normal FastAPI app locally, and as an AWS Lambda function behind
API Gateway via the Mangum adapter (see `handler` below and cdk/).
"""

from __future__ import annotations

from typing import Dict

from fastapi import FastAPI, HTTPException
from mangum import Mangum

from . import ai_verification, fraud_checks, storage
from .fraud_checks import FraudFlag
from .models import Decision, Invoice, InvoiceIn

app = FastAPI(
    title="Tank Invoice Guard",
    description=(
        "Fraud screening and AI-assisted supporting-document verification "
        "for freight invoice payables."
    ),
    version="0.1.0",
)

# In a real deployment this would be a lookup against the carrier's KYC
# record. Here it's a tiny in-memory registry: the first invoice we see
# from a carrier "registers" their payout account, and later invoices are
# checked against it.
_CARRIER_BANK_ACCOUNTS: Dict[str, str] = {}


@app.post("/invoices", response_model=Decision)
def submit_invoice(payload: InvoiceIn) -> Decision:
    invoice = Invoice(**payload.model_dump())
    history = storage.get_carrier_history(invoice.carrier_id)
    on_file_account = _CARRIER_BANK_ACCOUNTS.get(invoice.carrier_id)

    flags = fraud_checks.run_fraud_checks(invoice, history, on_file_account)

    consistent, ai_notes = ai_verification.verify_supporting_doc(invoice)
    if not consistent:
        flags.append(FraudFlag(code="doc_mismatch", severity="medium", detail=ai_notes))

    risk_score = fraud_checks.score_flags(flags)
    status = fraud_checks.decide(risk_score)

    decision = Decision(
        invoice_id=invoice.invoice_id,
        status=status,
        risk_score=risk_score,
        flags=flags,
        ai_notes=ai_notes,
    )

    storage.save_invoice_and_decision(invoice, decision)

    if invoice.carrier_id not in _CARRIER_BANK_ACCOUNTS and status != "rejected":
        _CARRIER_BANK_ACCOUNTS[invoice.carrier_id] = invoice.bank_account_last4

    return decision


@app.get("/invoices/{carrier_id}/{invoice_id}")
def get_invoice(carrier_id: str, invoice_id: str) -> dict:
    item = storage.get_invoice(carrier_id, invoice_id)
    if not item:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return item


@app.get("/invoices")
def list_invoices(limit: int = 50) -> list:
    return storage.list_all_invoices(limit)


# AWS Lambda entrypoint (see cdk/invoice_guard_stack.py -> handler="src.main.handler")
handler = Mangum(app)
