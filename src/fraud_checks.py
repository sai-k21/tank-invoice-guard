"""
Rule-based fraud and anomaly checks for freight invoices.

These mirror the real failure modes factoring companies deal with:
resubmitted invoices, a carrier suddenly dumping a burst of invoices,
an invoice far outside a carrier's normal range, and payout details
that quietly change (a classic account-takeover pattern in factoring).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from statistics import mean, pstdev
from typing import List, Optional

from .models import FraudFlag, Invoice

REQUIRED_FIELDS = [
    "carrier_name",
    "invoice_number",
    "load_number",
    "broker_name",
    "amount",
    "bank_account_last4",
]


def check_required_fields(invoice: Invoice) -> List[FraudFlag]:
    flags: List[FraudFlag] = []
    for field in REQUIRED_FIELDS:
        value = getattr(invoice, field, None)
        if value in (None, "", 0):
            flags.append(
                FraudFlag(
                    code="missing_field",
                    severity="high",
                    detail=f"Missing required field: {field}",
                )
            )
    return flags


def check_duplicate(invoice: Invoice, history: List[Invoice]) -> List[FraudFlag]:
    for past in history:
        same_carrier = past.carrier_id == invoice.carrier_id
        same_number = past.invoice_number == invoice.invoice_number
        same_amount = abs(past.amount - invoice.amount) < 0.01
        if same_carrier and same_number and same_amount:
            return [
                FraudFlag(
                    code="duplicate_invoice",
                    severity="high",
                    detail=f"Matches previously submitted invoice {past.invoice_id}",
                )
            ]
    return []


def check_velocity(
    invoice: Invoice,
    history: List[Invoice],
    window_minutes: int = 10,
    max_count: int = 5,
) -> List[FraudFlag]:
    now = datetime.fromisoformat(invoice.submitted_at)
    window_start = now - timedelta(minutes=window_minutes)
    recent = [
        h
        for h in history
        if h.carrier_id == invoice.carrier_id
        and datetime.fromisoformat(h.submitted_at) >= window_start
    ]
    if len(recent) >= max_count:
        return [
            FraudFlag(
                code="high_velocity",
                severity="medium",
                detail=(
                    f"{len(recent)} invoices submitted by this carrier in the "
                    f"last {window_minutes} minutes"
                ),
            )
        ]
    return []


def check_amount_anomaly(
    invoice: Invoice, history: List[Invoice], z_threshold: float = 3.0
) -> List[FraudFlag]:
    carrier_amounts = [h.amount for h in history if h.carrier_id == invoice.carrier_id]
    if len(carrier_amounts) < 3:
        # Not enough history for this carrier to judge what's normal yet.
        return []
    avg = mean(carrier_amounts)
    stdev = pstdev(carrier_amounts) or 1.0
    z = (invoice.amount - avg) / stdev
    if z > z_threshold:
        return [
            FraudFlag(
                code="amount_anomaly",
                severity="medium",
                detail=(
                    f"Amount ${invoice.amount:,.2f} is {z:.1f} standard "
                    f"deviations above this carrier's average (${avg:,.2f})"
                ),
            )
        ]
    return []


def check_bank_account_mismatch(
    invoice: Invoice, on_file_last4: Optional[str]
) -> List[FraudFlag]:
    if on_file_last4 and invoice.bank_account_last4 != on_file_last4:
        return [
            FraudFlag(
                code="bank_account_mismatch",
                severity="high",
                detail=(
                    f"Payout account ending {invoice.bank_account_last4} does not "
                    f"match the account on file ending {on_file_last4}"
                ),
            )
        ]
    return []


def run_fraud_checks(
    invoice: Invoice,
    history: List[Invoice],
    on_file_bank_last4: Optional[str],
) -> List[FraudFlag]:
    flags: List[FraudFlag] = []
    flags += check_required_fields(invoice)
    flags += check_duplicate(invoice, history)
    flags += check_velocity(invoice, history)
    flags += check_amount_anomaly(invoice, history)
    flags += check_bank_account_mismatch(invoice, on_file_bank_last4)
    return flags


_SEVERITY_WEIGHTS = {"low": 10, "medium": 30, "high": 60}


def score_flags(flags: List[FraudFlag]) -> int:
    return min(100, sum(_SEVERITY_WEIGHTS.get(f.severity, 0) for f in flags))


def decide(risk_score: int) -> str:
    if risk_score == 0:
        return "instant_approve"
    if risk_score >= 60:
        return "rejected"
    return "manual_review"
