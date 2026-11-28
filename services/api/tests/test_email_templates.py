"""Filling in the alert email (pure functions, no database)."""

from app.services.email_templates import (
    DEFAULT_SUBJECT,
    PLACEHOLDERS,
    STANDARD_DETAILS_TEMPLATE,
    EmailContent,
    compose,
    render,
    standard_details,
    unknown_placeholders,
)

VALUES = {
    "event_label": "Needs review",
    "invoice_number": "AOS-68878",
    "vendor": "Apex Office Supplies",
    "invoice_date": "2026-10-14",
    "currency": "EUR",
    "total": "1,284.00",
    "po_number": "PO-2026-0117",
    "summary": "Needs review: 1 problem. Billed 24 packs, only 20 were delivered.",
    "problems": "- Billed 24 packs, only 20 were delivered.",
    "link": "http://localhost:3001/review/42",
    "reviewed_by": None,
    "review_note": None,
}


def content(**changes: str | None) -> EmailContent:
    parts = {
        "subject_template": DEFAULT_SUBJECT,
        "intro": "",
        "details_template": None,
        "closing": "",
    }
    return EmailContent(**{**parts, **changes})


def test_placeholders_are_filled_in() -> None:
    assert render("{invoice_number} from {vendor}", VALUES) == (
        "AOS-68878 from Apex Office Supplies"
    )


def test_a_missing_value_becomes_a_dash() -> None:
    assert render("Note: {review_note}", VALUES) == "Note: —"


def test_unknown_names_are_found_once_each() -> None:
    template = "{totl} {vendor} {totl} {invoice_number.__class__} {Total}"

    assert unknown_placeholders(template) == ["totl", "Total"]


def test_only_plain_names_are_replaced() -> None:
    # Attribute or index access is not a placeholder, so nothing leaks out.
    template = "{vendor.__class__} {vendor[0]} {{vendor}}"

    assert render(template, VALUES) == (
        "{vendor.__class__} {vendor[0]} {Apex Office Supplies}"
    )


def test_the_default_email() -> None:
    email = compose(content(), VALUES)

    assert email.subject == "Needs review: invoice AOS-68878 from Apex Office Supplies"
    assert email.text.startswith("Needs review: 1 problem.")
    assert "Invoice: AOS-68878 (Apex Office Supplies), dated 2026-10-14" in email.text
    assert "Total: EUR 1,284.00" in email.text
    assert "Problems:\n- Billed 24 packs" in email.text
    assert email.text.endswith("Open it in InvoiceIQ: http://localhost:3001/review/42")


def test_intro_and_closing_wrap_the_details() -> None:
    email = compose(
        content(intro="Hi Sara, please check {invoice_number}.", closing="Thanks"),
        VALUES,
    )

    assert email.text.startswith("Hi Sara, please check AOS-68878.\n\nNeeds review")
    assert email.text.endswith("/review/42\n\nThanks")


def test_custom_details_replace_the_standard_ones() -> None:
    email = compose(content(details_template="Total due: {total} {currency}"), VALUES)

    assert email.text == "Total due: 1,284.00 EUR"


def test_blank_custom_details_fall_back_to_the_standard_ones() -> None:
    email = compose(content(details_template="   "), VALUES)

    assert email.text == standard_details(VALUES)


def test_the_subject_is_one_line() -> None:
    email = compose(content(subject_template="{summary}\n{vendor}"), VALUES)

    assert "\n" not in email.subject


def test_standard_details_leave_out_what_is_missing() -> None:
    text = standard_details({"summary": "All clear.", "invoice_number": "X-1"})

    assert text == "All clear.\n\nInvoice: X-1\nPurchase order: —"


def test_a_note_is_shown_with_who_wrote_it() -> None:
    values = {**VALUES, "reviewed_by": "Alex Morgan", "review_note": "Paid in part."}

    assert "Note from Alex Morgan:\nPaid in part." in standard_details(values)


def test_the_standard_template_uses_only_known_placeholders() -> None:
    assert unknown_placeholders(STANDARD_DETAILS_TEMPLATE) == []
    assert unknown_placeholders(DEFAULT_SUBJECT) == []
    assert "summary" in PLACEHOLDERS
