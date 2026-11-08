"""Shapes for the email settings: what can be saved, and what the page gets back."""

import re
from collections.abc import Iterable
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.email_templates import (
    DEFAULT_SUBJECT,
    PLACEHOLDERS,
    EmailContent,
    unknown_placeholders,
)

# Simple on purpose: name@domain.tld, no spaces. The mail server has the last word.
EMAIL = re.compile(r"^[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+$")
DOMAIN = re.compile(r"^@?[a-z0-9-]+(\.[a-z0-9-]+)+$")


class EmailSettingsData(BaseModel):
    """Everything a person can change. Checked before it is saved or previewed."""

    model_config = ConfigDict(from_attributes=True)

    recipients: list[str] = Field(default_factory=list, max_length=10)
    reply_to: str | None = Field(default=None, max_length=200)
    notify_needs_review: bool = True
    notify_approved: bool = False
    notify_rejected: bool = False
    subject_template: str = Field(default=DEFAULT_SUBJECT, min_length=1, max_length=200)
    intro: str = Field(default="", max_length=2000)
    details_template: str | None = Field(default=None, max_length=4000)
    closing: str = Field(default="", max_length=2000)
    allowed_senders: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("recipients")
    @classmethod
    def _check_recipients(cls, values: list[str]) -> list[str]:
        cleaned = _unique(value.strip().lower() for value in values)
        bad = [value for value in cleaned if not EMAIL.match(value)]
        if bad:
            raise ValueError(f"Not an email address: {', '.join(bad)}")
        return cleaned

    @field_validator("reply_to")
    @classmethod
    def _check_reply_to(cls, value: str | None) -> str | None:
        value = (value or "").strip().lower() or None
        if value and not EMAIL.match(value):
            raise ValueError(f"Not an email address: {value}")
        return value

    @field_validator("allowed_senders")
    @classmethod
    def _check_senders(cls, values: list[str]) -> list[str]:
        cleaned = _unique(value.strip().lower() for value in values)
        bad = [v for v in cleaned if not (EMAIL.match(v) or DOMAIN.match(v))]
        if bad:
            raise ValueError(
                f"Not an email address or domain: {', '.join(bad)}. "
                "Use billing@apex.com or apex.com."
            )
        return cleaned

    @field_validator("subject_template", "intro", "details_template", "closing")
    @classmethod
    def _check_placeholders(cls, value: str | None) -> str | None:
        unknown = unknown_placeholders(value or "")
        if unknown:
            names = ", ".join("{" + name + "}" for name in unknown)
            raise ValueError(
                f"Unknown placeholder {names}. "
                f"Use one of: {', '.join('{' + n + '}' for n in PLACEHOLDERS)}."
            )
        return value

    @property
    def content(self) -> EmailContent:
        return EmailContent(
            subject_template=self.subject_template,
            intro=self.intro,
            details_template=self.details_template,
            closing=self.closing,
        )


class Placeholder(BaseModel):
    name: str
    description: str


class EmailSettingsOut(EmailSettingsData):
    updated_at: datetime | None = None
    updated_by: str | None = None
    placeholders: list[Placeholder]
    standard_details_template: str
    # Whether outgoing events are switched on (N8N_WEBHOOK_URL is set).
    automations_enabled: bool


class RenderedEmail(BaseModel):
    """A finished email, ready for n8n to send."""

    to: list[str]
    reply_to: str | None
    subject: str
    text: str


class EmailPreview(BaseModel):
    subject: str
    text: str
    sample: str  # which invoice the preview uses, e.g. "AOS-68878 · Apex Office Supply"


def _unique(values: Iterable[str]) -> list[str]:
    """Without blanks and repeats, in the order given."""
    return [value for value in dict.fromkeys(values) if value]
