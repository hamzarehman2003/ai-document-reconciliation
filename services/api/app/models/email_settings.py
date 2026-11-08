"""Email settings for the whole workspace: who gets alerts, what they say, and
who may send documents to the intake inbox. There is only ever one row (id 1)."""

from sqlalchemy import String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin

SETTINGS_ID = 1


class EmailSettings(TimestampMixin, Base):
    __tablename__ = "email_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Alert emails: who gets them, who a reply goes to, and for which events.
    recipients: Mapped[list[str]] = mapped_column(JSONB, default=list)
    reply_to: Mapped[str | None] = mapped_column(String(200))
    notify_needs_review: Mapped[bool] = mapped_column(default=True)
    notify_approved: Mapped[bool] = mapped_column(default=False)
    notify_rejected: Mapped[bool] = mapped_column(default=False)
    # What the email says: {placeholders} are filled in when it is sent.
    subject_template: Mapped[str] = mapped_column(String(200))
    intro: Mapped[str] = mapped_column(Text, default="")
    details_template: Mapped[str | None] = mapped_column(Text)  # None = standard
    closing: Mapped[str] = mapped_column(Text, default="")
    # Email intake: only these senders (addresses or domains); empty = anyone.
    allowed_senders: Mapped[list[str]] = mapped_column(JSONB, default=list)
    updated_by: Mapped[str | None] = mapped_column(String(100))
