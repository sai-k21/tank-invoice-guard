"""Data models for the invoice guard service."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import List, Optional

from pydantic import BaseModel, Field


class InvoiceIn(BaseModel):
    """What a broker/factor submits when a carrier's invoice comes in."""

    carrier_id: str
    carrier_name: str
    invoice_number: str
    load_number: str
    broker_name: str
    amount: float = Field(gt=0)
    bank_account_last4: str
    # Simulated OCR/text-extraction output from the bill of lading or rate
    # confirmation that supposedly backs this invoice.
    supporting_doc_text: Optional[str] = None


class Invoice(InvoiceIn):
    invoice_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    submitted_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class FraudFlag(BaseModel):
    code: str
    severity: str  # "low" | "medium" | "high"
    detail: str


class Decision(BaseModel):
    invoice_id: str
    status: str  # "instant_approve" | "manual_review" | "rejected"
    risk_score: int
    flags: List[FraudFlag] = Field(default_factory=list)
    ai_notes: Optional[str] = None
