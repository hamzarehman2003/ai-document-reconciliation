"""Doors for automations such as n8n. They use an API key instead of a login."""

import base64
import binascii
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import AUTOMATION_ACTOR, IntakeActorDep
from app.db import SessionDep
from app.models import AuditAction, AuditObject
from app.routes.batches import (
    BinaryFile,
    check_file_count,
    store_incoming,
    store_uploads,
)
from app.schemas.batch import UploadResponse
from app.schemas.email_settings import RenderedEmail
from app.services import email_settings
from app.services.audit import Actor, record
from app.services.uploads import IncomingFile
from app.storage import StorageDep

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


@router.post("/inbound", status_code=201)
def inbound(
    session: SessionDep,
    storage: StorageDep,
    actor: IntakeActorDep,
    files: Annotated[list[BinaryFile], File(description="PDF, PNG or JPEG files")],
    sender: Annotated[str | None, Form(max_length=200)] = None,
    subject: Annotated[str | None, Form(max_length=200)] = None,
) -> UploadResponse:
    """Documents from an automation, e.g. an email inbox read by n8n.

    Exactly the same flow as the Upload page: checks, duplicates, AI reading,
    matching. Needs the `X-API-Key` header; the key can only upload.
    A sender not on the allowed list in Settings gets 403 (and a line in the log).
    """
    refuse_unknown_sender(session, actor, sender, subject)
    return store_uploads(session, storage, files, batch_name(sender, subject), actor)


class InboundFile(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content_base64: str


class InboundEmail(BaseModel):
    sender: str | None = Field(default=None, max_length=200)
    subject: str | None = Field(default=None, max_length=200)
    files: list[InboundFile] = Field(min_length=1)


@router.post("/inbound-json", status_code=201)
def inbound_json(
    session: SessionDep, storage: StorageDep, actor: IntakeActorDep, email: InboundEmail
) -> UploadResponse:
    """The same as /inbound, with the files as base64 in a JSON body.

    For automation tools that can't send several files in one multipart request
    (n8n's email intake uses this): all of an email's files become one batch.
    """
    refuse_unknown_sender(session, actor, email.sender, email.subject)
    check_file_count(len(email.files))
    try:
        incoming = [
            IncomingFile(
                filename=file.filename,
                content=base64.b64decode(file.content_base64, validate=True),
            )
            for file in email.files
        ]
    except binascii.Error as error:
        raise HTTPException(
            422, "A file's content_base64 is not valid base64."
        ) from error
    name = batch_name(email.sender, email.subject)
    return store_incoming(session, storage, incoming, name, actor)


def refuse_unknown_sender(
    session: Session, actor: Actor, sender: str | None, subject: str | None
) -> None:
    """403 (and a line in the log) for a sender not on the allowed list in Settings."""
    if email_settings.sender_allowed(email_settings.load(session), sender):
        return
    record(
        session,
        actor,
        AuditAction.EMAIL_SKIPPED,
        AuditObject.AUTOMATION,
        0,
        {"sender": sender, "subject": subject},
    )
    session.commit()
    raise HTTPException(
        403, f"{sender or 'An unknown sender'} is not on the allowed senders list."
    )


def batch_name(sender: str | None, subject: str | None) -> str:
    """'Email from billing@apex.com: Invoice AOS-68878', fitting the 200-char limit."""
    if not sender:
        return "Email intake"
    name = f"Email from {sender}"
    return (f"{name}: {subject}" if subject else name)[:200]


class AutomationError(BaseModel):
    """What n8n's error workflow reports. Sender and subject only for email intake."""

    workflow: str = Field(max_length=200)
    node: str | None = Field(default=None, max_length=200)
    message: str = Field(max_length=2000)
    sender: str | None = Field(default=None, max_length=200)
    subject: str | None = Field(default=None, max_length=200)


class AutomationErrorReply(BaseModel):
    email: RenderedEmail | None  # None when no alert recipients are set


@router.post("/automation-error")
def automation_error(
    session: SessionDep, _: IntakeActorDep, error: AutomationError
) -> AutomationErrorReply:
    """An n8n workflow failed: log it, and give back the email to send the admins."""
    record(
        session,
        AUTOMATION_ACTOR,
        AuditAction.AUTOMATION_FAILED,
        AuditObject.AUTOMATION,
        0,
        error.model_dump(),
    )
    session.commit()
    email = email_settings.failure_email(
        email_settings.load(session), **error.model_dump()
    )
    return AutomationErrorReply(email=email)
