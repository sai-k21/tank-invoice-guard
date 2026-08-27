"""
Creates the invoice table against DynamoDB Local (or any DynamoDB-compatible
endpoint set via DYNAMODB_ENDPOINT_URL). Not needed for real AWS deployment,
where the CDK stack (cdk/invoice_guard_stack.py) creates the table for you.

Usage:
    DYNAMODB_ENDPOINT_URL=http://localhost:8000 python scripts/setup_local_dynamodb.py
"""

import os

import boto3

TABLE_NAME = os.getenv("INVOICE_TABLE_NAME", "tank-invoice-guard")
ENDPOINT_URL = os.getenv("DYNAMODB_ENDPOINT_URL", "http://localhost:8000")


def main() -> None:
    client = boto3.client(
        "dynamodb",
        endpoint_url=ENDPOINT_URL,
        region_name=os.getenv("AWS_DEFAULT_REGION", "us-east-1"),
    )

    existing = client.list_tables().get("TableNames", [])
    if TABLE_NAME in existing:
        print(f"Table '{TABLE_NAME}' already exists at {ENDPOINT_URL}, nothing to do.")
        return

    client.create_table(
        TableName=TABLE_NAME,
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
    print(f"Created table '{TABLE_NAME}' at {ENDPOINT_URL}.")


if __name__ == "__main__":
    main()
