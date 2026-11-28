"""Fill in the alert email: subject, intro, details and closing, with {placeholders}.

Pure functions, no database. Only the names in PLACEHOLDERS are replaced, by plain
text substitution (never `str.format`), so a template can't reach anything else.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass

PLACEHOLDERS: dict[str, str] = {
    "event_label": "What happened: Needs review, Approved or Rejected",
    "invoice_number": "The invoice number",
    "vendor": "The vendor's name",
    "invoice_date": "The invoice date",
    "currency": "The currency code, e.g. EUR",
    "total": "The invoice total, e.g. 1,284.00",
    "po_number": "The purchase order number on the invoice",
    "summary": "One sentence saying where the invoice stands",
    "problems": "The problems found, one per line",
    "link": "A link to the invoice in InvoiceIQ",
    "reviewed_by": "Who approved or rejected it",
    "review_note": "Their note",
}

DEFAULT_SUBJECT = "{event_label}: invoice {invoice_number} from {vendor}"
MISSING = "—"  # shown for a value the invoice doesn't have

# The standard details as a template: the starting point for custom details.
STANDARD_DETAILS_TEMPLATE = """{summary}

Invoice: {invoice_number} ({vendor}), dated {invoice_date}
Total: {currency} {total}
Purchase order: {po_number}

Problems:
{problems}

Open it in InvoiceIQ: {link}"""

_PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")

Values = Mapping[str, str | None]


@dataclass(frozen=True)
class EmailContent:
    """The parts of the email that people can change in Settings."""

    subject_template: str
    intro: str
    details_template: str | None  # None = the standard details
    closing: str


@dataclass(frozen=True)
class EmailText:
    subject: str
    text: str


def unknown_placeholders(template: str) -> list[str]:
    """Names in {braces} that aren't placeholders, in order, without repeats."""
    names = _PLACEHOLDER.findall(template)
    return list(dict.fromkeys(name for name in names if name not in PLACEHOLDERS))


def render(template: str, values: Values) -> str:
    """Replace each known {placeholder}; missing values become a dash."""

    def replace(match: re.Match[str]) -> str:
        name = match[1]
        if name not in PLACEHOLDERS:
            return match[0]  # left as written (saving such a template is refused)
        return values.get(name) or MISSING

    return _PLACEHOLDER.sub(replace, template)


def standard_details(values: Values) -> str:
    """The usual details block. Lines without a value are left out."""
    lines = [values.get("summary") or "", ""]
    invoice = f"Invoice: {values.get('invoice_number') or MISSING}"
    if values.get("vendor"):
        invoice += f" ({values['vendor']})"
    if values.get("invoice_date"):
        invoice += f", dated {values['invoice_date']}"
    lines.append(invoice)
    if values.get("total"):
        lines.append(f"Total: {values.get('currency') or ''} {values['total']}".strip())
    lines.append(f"Purchase order: {values.get('po_number') or MISSING}")
    if values.get("problems"):
        lines += ["", "Problems:", values["problems"] or ""]
    if values.get("review_note"):
        lines += ["", f"Note from {values.get('reviewed_by') or MISSING}:"]
        lines.append(values["review_note"] or "")
    if values.get("link"):
        lines += ["", f"Open it in InvoiceIQ: {values['link']}"]
    return "\n".join(lines).strip()


def compose(content: EmailContent, values: Values) -> EmailText:
    """Subject and body: intro, details and closing, with empty parts left out."""
    subject = " ".join(render(content.subject_template, values).split())
    details = (
        render(content.details_template, values)
        if content.details_template and content.details_template.strip()
        else standard_details(values)
    )
    parts = [render(content.intro, values), details, render(content.closing, values)]
    text = "\n\n".join(part.strip() for part in parts if part.strip())
    return EmailText(subject=subject[:250], text=text)
