from datetime import datetime, timedelta, timezone

from src.fraud_checks import (
    check_amount_anomaly,
    check_bank_account_mismatch,
    check_duplicate,
    check_required_fields,
    check_velocity,
    decide,
    score_flags,
)
from src.models import Invoice


def make_invoice(**overrides):
    defaults = dict(
        carrier_id="carrier-1",
        carrier_name="Rapid Cargo Group",
        invoice_number="INV-1001",
        load_number="LOAD-55",
        broker_name="Big Factor Co",
        amount=2157.00,
        bank_account_last4="4417",
        supporting_doc_text="Load LOAD-55 total due 2,157.00",
    )
    defaults.update(overrides)
    return Invoice(**defaults)


def test_clean_invoice_has_no_required_field_flags():
    invoice = make_invoice()
    assert check_required_fields(invoice) == []


def test_missing_field_is_flagged():
    invoice = make_invoice(broker_name="")
    flags = check_required_fields(invoice)
    assert len(flags) == 1
    assert flags[0].code == "missing_field"
    assert flags[0].severity == "high"


def test_duplicate_invoice_is_detected():
    original = make_invoice()
    duplicate = make_invoice()
    duplicate.invoice_id = "a-different-id"
    flags = check_duplicate(duplicate, history=[original])
    assert len(flags) == 1
    assert flags[0].code == "duplicate_invoice"


def test_different_amount_is_not_a_duplicate():
    original = make_invoice()
    similar = make_invoice(amount=9999.00)
    similar.invoice_id = "a-different-id"
    assert check_duplicate(similar, history=[original]) == []


def test_velocity_flag_triggers_past_threshold():
    now = datetime.now(timezone.utc)
    history = [
        make_invoice(
            invoice_number=f"INV-{i}",
            submitted_at=(now - timedelta(minutes=1)).isoformat(),
        )
        for i in range(5)
    ]
    new_invoice = make_invoice(invoice_number="INV-NEW", submitted_at=now.isoformat())
    flags = check_velocity(new_invoice, history)
    assert len(flags) == 1
    assert flags[0].code == "high_velocity"


def test_velocity_flag_does_not_trigger_below_threshold():
    now = datetime.now(timezone.utc)
    history = [
        make_invoice(
            invoice_number=f"INV-{i}",
            submitted_at=(now - timedelta(minutes=1)).isoformat(),
        )
        for i in range(2)
    ]
    new_invoice = make_invoice(invoice_number="INV-NEW", submitted_at=now.isoformat())
    assert check_velocity(new_invoice, history) == []


def test_amount_anomaly_flags_outlier_against_history():
    now = datetime.now(timezone.utc).isoformat()
    history = [
        make_invoice(invoice_number=f"INV-{i}", amount=2000 + i * 10, submitted_at=now)
        for i in range(5)
    ]
    outlier = make_invoice(invoice_number="INV-OUT", amount=50000, submitted_at=now)
    flags = check_amount_anomaly(outlier, history)
    assert len(flags) == 1
    assert flags[0].code == "amount_anomaly"


def test_amount_anomaly_skips_when_not_enough_history():
    history = [make_invoice(invoice_number="INV-0", amount=2000)]
    new_invoice = make_invoice(invoice_number="INV-NEW", amount=50000)
    assert check_amount_anomaly(new_invoice, history) == []


def test_bank_account_mismatch_is_flagged():
    invoice = make_invoice(bank_account_last4="9999")
    flags = check_bank_account_mismatch(invoice, on_file_last4="4417")
    assert len(flags) == 1
    assert flags[0].severity == "high"


def test_bank_account_match_is_not_flagged():
    invoice = make_invoice(bank_account_last4="4417")
    assert check_bank_account_mismatch(invoice, on_file_last4="4417") == []


def test_score_and_decision_mapping():
    assert decide(score_flags([])) == "instant_approve"
    assert decide(30) == "manual_review"
    assert decide(60) == "rejected"
