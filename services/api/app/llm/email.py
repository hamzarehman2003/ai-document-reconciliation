"""Draft a polite email to a vendor about the problems found on an invoice.

The AI only words the email. Every fact (names, numbers, the problems) comes from
the app, and app/services/vendor_email.py refuses a draft that contains a number
the facts don't have, so a person never has to catch an invented amount.
"""

from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel, Field


@dataclass(frozen=True)
class VendorEmailFacts:
    vendor_name: str
    buyer_name: str
    sender_name: str
    invoice_number: str
    invoice_date: str
    po_number: str
    total: str
    problems: list[str]  # the rules' own messages, e.g. "CPF-15: billed 10, ..."


class EmailDraft(BaseModel):
    subject: str = Field(max_length=200)
    body: str = Field(max_length=4000)


class EmailWriter(Protocol):
    def draft_vendor_email(self, facts: VendorEmailFacts) -> EmailDraft: ...


EMAIL_INSTRUCTIONS = """\
You write short, polite business emails for an accounts payable team.
Write an email to the vendor about the invoice problems listed below, asking
them to confirm or send a corrected invoice.

Rules:
- Use only the facts given. Do not add any number, amount, date, deadline,
  percentage or item that is not in the facts.
- Copy invoice numbers, PO numbers, item codes, quantities and amounts exactly
  as given.
- Explain each problem in one plain sentence. Be friendly and factual, not
  accusing. No placeholders like [Name].
- Sign with the sender's name and the buyer's company.
- The subject names the invoice number.
- Layout, with a blank line between the parts: the greeting on its own line;
  one short paragraph saying which invoice and purchase order this is about;
  the problems as a list with "- " in front of each; one sentence asking them
  to confirm or send a corrected invoice; then "Kind regards," with the
  sender's name and the buyer's company on separate lines below it.
"""


def build_email_prompt(facts: VendorEmailFacts) -> str:
    problems = "\n".join(f"- {problem}" for problem in facts.problems)
    return f"""{EMAIL_INSTRUCTIONS}
Facts:
Vendor: {facts.vendor_name}
Our company (buyer): {facts.buyer_name}
Sender: {facts.sender_name}
Invoice: {facts.invoice_number}, dated {facts.invoice_date}, total {facts.total}
Purchase order: {facts.po_number}
Problems found:
{problems}
"""
