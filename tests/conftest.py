import os

import pytest


@pytest.fixture(autouse=True)
def aws_test_environment():
    """Fake credentials so boto3/moto never touch real AWS during tests."""
    os.environ["AWS_ACCESS_KEY_ID"] = "testing"
    os.environ["AWS_SECRET_ACCESS_KEY"] = "testing"
    os.environ["AWS_SECURITY_TOKEN"] = "testing"
    os.environ["AWS_SESSION_TOKEN"] = "testing"
    os.environ["AWS_DEFAULT_REGION"] = "us-east-1"
    os.environ["INVOICE_TABLE_NAME"] = "test-invoice-table"
    # Make sure the AI path exercises the deterministic fallback in tests.
    os.environ.pop("ANTHROPIC_API_KEY", None)
    yield
