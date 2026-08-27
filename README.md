# Tank Invoice Guard

**What this is, in plain terms:** an API that a factoring or payables team
could plug in front of their invoice intake. When a freight invoice comes
in, it automatically checks it for the fraud patterns that actually show up
in this industry, cross-checks it against its supporting paperwork using
AI, and returns one of three decisions, instant approval, hold for human
review, or reject, with the specific reasons attached. It's tested (22
passing tests) and built on the same infrastructure Tank Payments runs on
(Python, AWS Lambda, DynamoDB, deployed via CDK).

## Live demo

- **API docs (interactive):** https://2ssghb9np1.execute-api.us-east-2.amazonaws.com/docs
- Running live on AWS Lambda + API Gateway + DynamoDB, not just on a laptop.
  *(If this link is ever down, the repo is fully runnable locally in under
  five minutes, see "Running it locally" below.)*

## Why this, specifically

This isn't a generic CRUD demo. It's built against two things Tank Payments
says about its own product:

- Payables Automation page: *"AI verifies supporting docs and amounts,
  reducing errors before funds are released."*
- The open Software Engineer listing's "Technical challenges" section calls
  out both **Advanced AI Models** for document processing and risk
  assessment, and **Fraud Mitigation** with real-time detection.

That's exactly what this does: an invoice comes in, gets checked against a
carrier's own history for the patterns that actually show up in freight
factoring fraud, gets cross-checked against its supporting document text,
and comes out the other end as `instant_approve`, `manual_review`, or
`rejected` with the specific reasons attached.

It also intentionally mirrors Tank's stated stack rather than a generic
one: **Python microservices, running serverless on AWS (Lambda, DynamoDB,
CDK)**.

## What it checks

| Check | What it catches |
|---|---|
| Required fields | Incomplete submissions |
| Duplicate invoice | Same carrier, invoice number, and amount resubmitted |
| Velocity | A carrier suddenly dumping many invoices in a short window |
| Amount anomaly | An invoice far outside a carrier's normal range (z-score against their history) |
| Bank account mismatch | Payout account changing after the first invoice — the classic factoring account-takeover pattern |
| Document consistency | Invoice's claimed load number and amount not showing up in its supporting document text |

Each check is a small, independently testable pure function in
`src/fraud_checks.py`. Flags carry a severity; severities sum into a risk
score; the score maps to a decision. All of that is deliberately simple and
inspectable rather than a black box, because "why was this held" is exactly
the question a factor or broker will ask.

## Proof it works

Real responses, captured from the live deployment above with a real
`ANTHROPIC_API_KEY` configured, not written by hand and not the deterministic
fallback. Note the invoice text spells the amount out in words
("three thousand four hundred twenty dollars and fifty cents") rather than
digits — a plain substring match could never confirm that, this is Claude
actually reading and reasoning about it.

A clean invoice gets approved instantly, with genuinely AI-generated reasoning:

```json
{
  "invoice_id": "0ea4af06-4d37-4b9c-81e9-ce3254f75cc1",
  "status": "instant_approve",
  "risk_score": 0,
  "flags": [],
  "ai_notes": "CONSISTENT\nThe invoice's load number (LOAD-99) and amount ($1,875.00) both match the supporting document, which references the same load number and an amount of \"one thousand eight hundred seventy-five dollars,\" which is the written form of $1,875.00."
}
```

The same invoice resubmitted gets caught and rejected, with the reason attached:

```json
{
  "invoice_id": "e571b678-cc98-4666-bb17-091129452539",
  "status": "rejected",
  "risk_score": 60,
  "flags": [
    {
      "code": "duplicate_invoice",
      "severity": "high",
      "detail": "Matches previously submitted invoice 85a9e4d3-9161-4bcf-9eb3-14ac58fdc482"
    }
  ],
  "ai_notes": "CONSISTENT\nThe invoice amount of $3,420.50 matches the supporting document's written amount of \"three thousand four hundred twenty dollars and fifty cents,\" and the load number LOAD-88 is identical in both documents."
}
```

## AI verification, honestly

`src/ai_verification.py` cross-checks the invoice against its supporting
document text. If `ANTHROPIC_API_KEY` is set, it asks Claude to do the
consistency check (catches things a substring match can't, like an amount
spelled out in words — see "Proof it works" above for a real example of
exactly that). If no key is set, it falls back to a deterministic heuristic
so the service — and its whole test suite — never depends on live
credentials. That fallback isn't a placeholder; it's the same code path
that would run in a cost-conscious production deployment for the cheap
majority of cases, with the AI path reserved for ambiguous ones. If the
Claude call itself fails for any reason (network blip, slow cold start), it
fails safe to the same heuristic rather than 500ing the whole request.

## Running it locally

```bash
pip install -r requirements.txt
```

**Option A — fully offline, no AWS account (DynamoDB Local):**

```bash
docker run -d -p 8000:8000 --name dynamodb-local amazon/dynamodb-local
cp .env.example .env    # PowerShell: Copy-Item .env.example .env
python scripts/setup_local_dynamodb.py   # creates the table once
uvicorn src.main:app --reload --port 8080 --env-file .env
```

Using `--env-file` instead of setting `$env:`/`export` variables by hand
matters here: uvicorn's `--reload` mode spawns a separate watcher/server
process pair, and manually-set shell variables don't always survive that
handoff. `--env-file` loads them directly into the process uvicorn actually
runs, every time, reliably.

**Option B — against a real AWS account:**

```bash
aws configure   # or export AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY
aws dynamodb create-table --table-name tank-invoice-guard \
  --attribute-definitions AttributeName=pk,AttributeType=S AttributeName=sk,AttributeType=S \
  --key-schema AttributeName=pk,KeyType=HASH AttributeName=sk,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST
uvicorn src.main:app --reload
```

Either way, then:

```bash
curl -X POST localhost:8000/invoices -H "Content-Type: application/json" -d '{
  "carrier_id": "carrier-1",
  "carrier_name": "Rapid Cargo Group",
  "invoice_number": "INV-1001",
  "load_number": "LOAD-55",
  "broker_name": "Big Factor Co",
  "amount": 2157.00,
  "bank_account_last4": "4417",
  "supporting_doc_text": "Load LOAD-55 total due 2,157.00"
}'
```

Submit it a second time with the same numbers and watch the response
switch to `rejected` with a `duplicate_invoice` flag — that's the fraud
logic actually working, not just returning 200. (See "Proof it works"
above for the real captured response.)

## Tests

```bash
pytest -q
```

22 tests, all mocking AWS via `moto` so nothing here touches a real
account. Covers the fraud rules in isolation, the document-verification
fallback, and the API end to end (submit, duplicate detection, bank-account
change detection, fetch, list, 404 handling).

## Deploying (CDK)

`cdk/` defines the actual infrastructure: an HTTP API Gateway in front of a
Lambda function (FastAPI via Mangum) backed by a single DynamoDB table,
with the Lambda's IAM role scoped to read/write on just that table.
Dependencies are installed inside a Lambda-compatible Docker image during
`cdk deploy` (via `requirements-lambda.txt`), so the deployed package
matches Lambda's Linux runtime regardless of what OS you're deploying
from — this needs Docker running locally.

```bash
pip install aws-cdk-lib constructs
npm install -g aws-cdk   # if you don't already have the CDK CLI
aws configure            # if you haven't already
cd cdk
cdk bootstrap            # first time only, per AWS account/region
cdk deploy
```

Optional: set `ANTHROPIC_API_KEY` in your shell before running `cdk deploy`
to enable the real AI verification path in the deployed Lambda (see "AI
verification, honestly" above). It's read from your local environment at
deploy time and passed through to the Lambda's config, it's never written
into any file that gets committed.

`cdk deploy` prints an `ApiUrl` output when it finishes — that's a real,
live endpoint you can hit:

```bash
curl -X POST <ApiUrl>invoices -H "Content-Type: application/json" -d '{
  "carrier_id": "carrier-1",
  "carrier_name": "Rapid Cargo Group",
  "invoice_number": "INV-1001",
  "load_number": "LOAD-55",
  "broker_name": "Big Factor Co",
  "amount": 2157.00,
  "bank_account_last4": "4417",
  "supporting_doc_text": "Load LOAD-55 total due 2,157.00"
}'
```

DynamoDB and this Lambda are both pay-per-request, so an idle stack costs
close to nothing, but run `cdk destroy` from `cdk/` when you're done with
it if you don't want it running indefinitely.

## What's a stretch, on purpose

- The carrier's on-file bank account is an in-memory dict for this demo
  (`_CARRIER_BANK_ACCOUNTS` in `src/main.py`), registered from a carrier's
  first invoice. A real deployment would pull this from KYC/onboarding
  records instead of trusting the first submission.
- No auth on the API. Real deployment would sit this behind whatever
  broker/factor authentication Tank already uses.
- The amount-anomaly check needs at least 3 prior invoices from a carrier
  before it has enough history to judge what's normal — noted directly in
  the code rather than silently under-flagging new carriers.

None of that is hidden or glossed over — it's exactly what I'd expect to
come up in a technical screen, and I'd rather have those conversations
about real trade-offs in a real codebase than about a mockup.
