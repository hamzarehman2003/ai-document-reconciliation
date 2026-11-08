"""Email settings: load and save them, and write the alert emails n8n sends.

The app writes each email (from the settings and the case) and n8n only sends it,
so changing the wording or the recipients never needs a change in n8n.
"""

from email.utils import parseaddr

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    AuditAction,
    AuditObject,
    EmailSettings,
    MatchCase,
    MatchStatus,
    ReviewStatus,
)
from app.models.email_settings import SETTINGS_ID
from app.schemas.email_settings import EmailSettingsData, RenderedEmail
from app.services.audit import Actor, record
from app.services.email_templates import Values, compose
from app.services.events import EVENT_LABELS, Event
from app.services.summary import summarize

# Used by the preview and the test email when there is no invoice yet.
SAMPLE_VALUES: dict[str, str | None] = {
    "invoice_number": "AOS-68878",
    "vendor": "Apex Office Supplies",
    "invoice_date": "2026-10-14",
    "currency": "EUR",
    "total": "1,284.00",
    "po_number": "PO-2026-0117",
    "summary": "Needs review: 1 problem. Billed 24 packs of A4 paper, "
    "but only 20 were delivered.",
    "problems": "- Billed 24 packs of A4 paper, but only 20 were delivered.",
    "link": None,
    "reviewed_by": None,
    "review_note": None,
}


def load(session: Session) -> EmailSettingsData:
    """The saved settings, or the defaults when nobody has saved any yet."""
    row = session.get(EmailSettings, SETTINGS_ID)
    return EmailSettingsData.model_validate(row) if row else EmailSettingsData()


def save(
    session: Session, data: EmailSettingsData, actor: Actor, actor_email: str
) -> EmailSettings:
    """Save the settings and log which ones changed. Does not commit.

    An empty reply-to becomes the address of the person saving, so a reply to
    an alert always reaches someone.
    """
    if data.reply_to is None and actor_email:
        data = data.model_copy(update={"reply_to": actor_email.lower()})
    before = load(session)
    row = session.get(EmailSettings, SETTINGS_ID) or EmailSettings(id=SETTINGS_ID)
    for field, value in data.model_dump().items():
        setattr(row, field, value)
    row.updated_by = actor.name
    session.add(row)

    changed = [
        field
        for field in EmailSettingsData.model_fields
        if getattr(before, field) != getattr(data, field)
    ]
    if changed:
        record(
            session,
            actor,
            AuditAction.SETTINGS_CHANGED,
            AuditObject.SETTINGS,
            SETTINGS_ID,
            {"changed": changed},
        )
    return row


def case_link(case: MatchCase) -> str:
    return f"{settings.web_url}/review/{case.invoice_id}"


def case_values(event: Event, case: MatchCase) -> dict[str, str | None]:
    """The placeholder values for one case."""
    invoice = case.invoice
    problems = "\n".join(f"- {problem.message}" for problem in case.discrepancies)
    return {
        "event_label": EVENT_LABELS[event],
        "invoice_number": invoice.document_number,
        "vendor": invoice.vendor_name,
        "invoice_date": invoice.issue_date.isoformat() if invoice.issue_date else None,
        "currency": invoice.currency,
        "total": f"{invoice.total:,.2f}" if invoice.total is not None else None,
        "po_number": invoice.po_reference,
        "summary": summarize(case).text,
        "problems": problems or None,
        "link": case_link(case),
        "reviewed_by": case.reviewed_by,
        "review_note": case.review_note,
    }


def sample_case(session: Session) -> MatchCase | None:
    """The invoice the preview shows: the newest one that needs review and has
    no decision yet, like a real alert; otherwise the newest one."""
    query = (
        select(MatchCase)
        .order_by(
            MatchCase.status != MatchStatus.NEEDS_REVIEW,
            MatchCase.review_status != ReviewStatus.PENDING,
            MatchCase.id.desc(),
        )
        .limit(1)
    )
    return session.scalars(query).first()


def sample_values(
    session: Session, event: Event | None = None
) -> dict[str, str | None]:
    """Values for the preview and the test email: a real case, or demo values."""
    case = sample_case(session)
    if case is None:
        label = EVENT_LABELS[event or Event.CASE_NEEDS_REVIEW]
        return {**SAMPLE_VALUES, "event_label": label}
    return case_values(event or _event_for(case), case)


def describe_sample(values: Values) -> str:
    """'AOS-68878 · Apex Office Supplies', to say which invoice a preview shows."""
    parts = [values.get("invoice_number"), values.get("vendor")]
    return " · ".join(part for part in parts if part) or "a sample invoice"


def notify(data: EmailSettingsData, event: Event) -> bool:
    """Whether this event sends an email at all."""
    if not data.recipients:
        return False
    return {
        Event.CASE_NEEDS_REVIEW: data.notify_needs_review,
        Event.CASE_APPROVED: data.notify_approved,
        Event.CASE_REJECTED: data.notify_rejected,
        Event.TEST: True,
    }[event]


def write_email(data: EmailSettingsData, values: Values) -> RenderedEmail:
    text = compose(data.content, values)
    return RenderedEmail(
        to=data.recipients, reply_to=data.reply_to, subject=text.subject, text=text.text
    )


def email_for(session: Session, event: Event, case: MatchCase) -> RenderedEmail | None:
    """The email for this event, or None when it shouldn't send one."""
    data = load(session)
    if not notify(data, event):
        return None
    return write_email(data, case_values(event, case))


def sender_allowed(data: EmailSettingsData, sender: str | None) -> bool:
    """Whether the intake accepts documents from this sender ('Name <a@b.com>' is fine).

    An empty list allows everyone. Entries are addresses (billing@apex.com) or
    domains (apex.com or @apex.com).
    """
    if not data.allowed_senders:
        return True
    address = parseaddr(sender or "")[1].strip().lower()
    if "@" not in address:
        return False
    domain = address.rsplit("@", 1)[1]
    for entry in data.allowed_senders:
        if entry.startswith("@") or "@" not in entry:
            if domain == entry.lstrip("@"):
                return True
        elif address == entry:
            return True
    return False


def failure_email(
    data: EmailSettingsData,
    workflow: str,
    node: str | None,
    message: str,
    sender: str | None = None,
    subject: str | None = None,
) -> RenderedEmail | None:
    """Fixed wording for 'an automation failed', to the alert recipients."""
    if not data.recipients:
        return None
    step = f' at the step "{node}"' if node else ""
    lines = [f'The n8n workflow "{workflow}" stopped{step}:', "", message]
    if sender:
        about = f' ("{subject}")' if subject else ""
        lines += [
            "",
            f"It was handling an email from {sender}{about}. Its documents may not "
            "have been uploaded: check the Upload page, and if they are missing ask "
            "the sender to send them again or upload them by hand.",
        ]
    lines += ["", "The run's details are in n8n under Executions."]
    return RenderedEmail(
        to=data.recipients,
        reply_to=data.reply_to,
        subject=f"InvoiceIQ automation failed: {workflow}"[:250],
        text="\n".join(lines),
    )


def _event_for(case: MatchCase) -> Event:
    if case.review_status is ReviewStatus.APPROVED:
        return Event.CASE_APPROVED
    if case.review_status is ReviewStatus.REJECTED:
        return Event.CASE_REJECTED
    return Event.CASE_NEEDS_REVIEW
