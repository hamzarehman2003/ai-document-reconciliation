"""An email to the vendor about an invoice's problems, worded by the AI.

The facts come from the match case (the rules' own problem messages), and a draft
that contains any number the facts don't is refused, so the AI can't slip in an
amount, quantity or date that nobody checked. Nothing is sent: the reviewer
edits and copies the draft.
"""

import re
from decimal import Decimal, InvalidOperation

from app.llm import get_email_writer
from app.llm.email import EmailDraft, VendorEmailFacts
from app.models import MatchCase

# A standalone number (amount, quantity, percentage, year), not digits inside a
# code such as CPF-15 or INV-5A7B, which are copied text rather than values.
NUMBER = re.compile(r"(?<![\w.,-])\d[\d,]*(?:\.\d+)?(?![\w-])")
UNKNOWN = "(not on the invoice)"


class NothingToRaiseError(Exception):
    """The invoice has no problems, so there is nothing to ask the vendor."""


class UntrustedDraftError(Exception):
    """The AI's draft contained a number that is not in the facts."""


def facts_for_case(case: MatchCase, sender_name: str) -> VendorEmailFacts:
    invoice = case.invoice
    total = f"{invoice.currency or ''} {invoice.total:,.2f}" if invoice.total else None
    return VendorEmailFacts(
        vendor_name=invoice.vendor_name or UNKNOWN,
        buyer_name=invoice.buyer_name or UNKNOWN,
        sender_name=sender_name,
        invoice_number=invoice.document_number or UNKNOWN,
        invoice_date=invoice.issue_date.strftime("%d %B %Y")
        if invoice.issue_date
        else UNKNOWN,
        po_number=invoice.po_reference or UNKNOWN,
        total=(total or UNKNOWN).strip(),
        problems=[problem.message for problem in case.discrepancies],
    )


def draft_vendor_email(case: MatchCase, sender_name: str) -> EmailDraft:
    """Ask the AI for a draft and check it. Raises NothingToRaiseError,
    UntrustedDraftError, or the AI's own errors (busy, rejected)."""
    if not case.discrepancies:
        raise NothingToRaiseError("This invoice has no problems to raise.")
    facts = facts_for_case(case, sender_name)
    draft = get_email_writer().draft_vendor_email(facts)
    invented = numbers_in(f"{draft.subject}\n{draft.body}") - numbers_in(
        " ".join(str(value) for value in vars(facts).values())
    )
    if invented:
        shown = ", ".join(sorted(str(number) for number in invented))
        raise UntrustedDraftError(
            f"The AI's draft mentioned a number that isn't on the invoice ({shown}), "
            "so it was not shown. Please try again."
        )
    return draft


def numbers_in(text: str) -> set[Decimal]:
    """Every number in the text, as a value: '1,062.83' and '1062.830' are equal."""
    numbers = set()
    for match in NUMBER.findall(text):
        try:
            numbers.add(Decimal(match.replace(",", "")))
        except InvalidOperation:
            continue
    return numbers
