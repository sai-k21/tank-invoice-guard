"""
Cross-checks an invoice's claimed load number and amount against its
supporting document text (e.g. an OCR'd bill of lading or rate confirmation).

If ANTHROPIC_API_KEY is set, this calls Claude to do the consistency check
with real language understanding (catches things like the amount being
written out as "two thousand one hundred fifty-seven dollars"). If no key
is configured, it falls back to a deterministic substring check so the
service -- and its test suite -- never depends on live credentials.
"""

from __future__ import annotations

import os
from typing import Tuple

from .models import Invoice


def verify_supporting_doc(invoice: Invoice) -> Tuple[bool, str]:
    doc_text = invoice.supporting_doc_text or ""
    if not doc_text:
        return False, "No supporting document text was provided to verify against."

    if os.getenv("ANTHROPIC_API_KEY"):
        try:
            return _verify_with_claude(invoice, doc_text)
        except Exception as exc:
            consistent, notes = _verify_with_heuristic(invoice, doc_text)
            return consistent, f"{notes} (AI check unavailable, used fallback: {exc})"
    return _verify_with_heuristic(invoice, doc_text)


def _verify_with_heuristic(invoice: Invoice, doc_text: str) -> Tuple[bool, str]:
    amount_variants = {f"{invoice.amount:,.2f}", f"{invoice.amount:.2f}"}
    load_present = invoice.load_number in doc_text
    amount_present = any(variant in doc_text for variant in amount_variants)

    if load_present and amount_present:
        return True, "Load number and amount both found in the supporting document text."

    missing = []
    if not load_present:
        missing.append("load number")
    if not amount_present:
        missing.append("amount")
    return False, f"Supporting document text does not confirm: {', '.join(missing)}."


def _verify_with_claude(invoice: Invoice, doc_text: str) -> Tuple[bool, str]:
    import anthropic  # imported lazily so the package is only required in this path

    client = anthropic.Anthropic()
    prompt = (
        "You are checking a freight invoice against its supporting document.\n"
        f"Invoice claims load number {invoice.load_number} and amount "
        f"${invoice.amount:,.2f}.\n\n"
        f"Supporting document text:\n{doc_text}\n\n"
        "Reply with CONSISTENT or INCONSISTENT on the first line, then one "
        "sentence explaining why."
    )
    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=200,
        messages=[{"role": "user", "content": prompt}],
    )
    text = response.content[0].text
    consistent = text.strip().upper().startswith("CONSISTENT")
    return consistent, text
