"""The events InvoiceIQ tells automations (n8n) about."""

from enum import StrEnum


class Event(StrEnum):
    CASE_NEEDS_REVIEW = "case.needs_review"
    CASE_APPROVED = "case.approved"
    CASE_REJECTED = "case.rejected"
    TEST = "test"  # "Send test email" on the Settings page


EVENT_LABELS = {
    Event.CASE_NEEDS_REVIEW: "Needs review",
    Event.CASE_APPROVED: "Approved",
    Event.CASE_REJECTED: "Rejected",
    Event.TEST: "Test email",
}
