"""Test stand-ins for outside services (no network, no quota, known answers)."""

import io
import urllib.error
import urllib.request
from typing import Any

from app.llm.base import ExtractionResult, PreparedDocument
from app.llm.email import EmailDraft, VendorEmailFacts
from app.llm.schema import DocumentExtraction, ExtractedLineItem


def sample_extraction() -> DocumentExtraction:
    """What a correct AI answer for a small invoice looks like."""
    return DocumentExtraction(
        doc_type="invoice",
        document_number="AOS-68878",
        vendor_name="Apex Office Supplies",
        buyer_name="Brightline Retail Ltd",
        issue_date="2026-01-12",
        due_date="2026-02-11",
        po_reference="PO-2026-0001",
        currency="usd",
        subtotal=1234.5,
        tax=98.76,
        total=1333.26,
        line_items=[
            ExtractedLineItem(
                sku="AOS-1001",
                description="A4 copy paper, 80gsm (box of 5 reams)",
                quantity=5,
                quantity_ordered=None,
                unit_price=24.5,
                line_total=122.5,
            ),
            ExtractedLineItem(
                sku="AOS-1008",
                description="Printer toner, black XL",
                quantity=16.25,
                quantity_ordered=None,
                unit_price=68,
                line_total=1105,
            ),
        ],
    )


class FakeExtractor:
    """Stands in for Gemini. Set `error` to make it fail."""

    def __init__(self) -> None:
        self.calls = 0
        self.data = sample_extraction()
        self.error: Exception | None = None

    def extract(self, document: PreparedDocument) -> ExtractionResult:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return ExtractionResult(
            data=self.data,
            model="fake-model",
            input_tokens=1000,
            output_tokens=200,
            duration_ms=5,
        )


class FakeEmailWriter:
    """Stands in for Gemini when drafting vendor emails. Set `draft` to return a
    fixed answer, or `error` to make it fail; `facts` is what it was given."""

    def __init__(self) -> None:
        self.calls = 0
        self.facts: VendorEmailFacts | None = None
        self.draft: EmailDraft | None = None
        self.error: Exception | None = None

    def draft_vendor_email(self, facts: VendorEmailFacts) -> EmailDraft:
        self.calls += 1
        self.facts = facts
        if self.error is not None:
            raise self.error
        if self.draft is not None:
            return self.draft
        problems = "\n".join(f"- {problem}" for problem in facts.problems)
        return EmailDraft(
            subject=f"Invoice {facts.invoice_number}: please check",
            body=f"Dear {facts.vendor_name},\n\n{problems}\n\n{facts.sender_name}",
        )


class FakeN8n:
    """Stands in for urlopen: remembers the request, or fails with a status."""

    def __init__(self, status: int = 200) -> None:
        self.status = status
        self.requests: list[urllib.request.Request] = []

    def __call__(self, request: urllib.request.Request, timeout: float) -> Any:
        self.requests.append(request)
        if self.status >= 400:
            raise urllib.error.HTTPError(
                request.full_url, self.status, "error", {}, io.BytesIO()
            )
        return io.BytesIO()  # a context manager, like a real response
