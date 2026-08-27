from src.ai_verification import verify_supporting_doc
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


def test_consistent_document_passes():
    invoice = make_invoice()
    consistent, notes = verify_supporting_doc(invoice)
    assert consistent is True
    assert "confirmed" not in notes.lower()  # sanity: message reads naturally


def test_missing_load_number_fails():
    invoice = make_invoice(supporting_doc_text="Total due 2,157.00 for shipment")
    consistent, notes = verify_supporting_doc(invoice)
    assert consistent is False
    assert "load number" in notes


def test_missing_amount_fails():
    invoice = make_invoice(supporting_doc_text="Load LOAD-55 delivered on time")
    consistent, notes = verify_supporting_doc(invoice)
    assert consistent is False
    assert "amount" in notes


def test_no_supporting_doc_fails_closed():
    invoice = make_invoice(supporting_doc_text=None)
    consistent, notes = verify_supporting_doc(invoice)
    assert consistent is False
