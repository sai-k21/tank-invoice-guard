#!/usr/bin/env python3
import aws_cdk as cdk
from invoice_guard_stack import InvoiceGuardStack

app = cdk.App()
InvoiceGuardStack(app, "TankInvoiceGuardStack")
app.synth()
