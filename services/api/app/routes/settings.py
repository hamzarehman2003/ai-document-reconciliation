"""Workspace settings: the alert emails n8n sends and who may email documents in."""

import json
import urllib.error

from fastapi import APIRouter, HTTPException
from sqlalchemy.orm import Session

from app.auth import CurrentUserDep
from app.config import settings
from app.db import SessionDep
from app.models import EmailSettings
from app.models.email_settings import SETTINGS_ID
from app.schemas.email_settings import (
    EmailPreview,
    EmailSettingsData,
    EmailSettingsOut,
    Placeholder,
)
from app.services import email_settings
from app.services.email_templates import PLACEHOLDERS, STANDARD_DETAILS_TEMPLATE
from app.services.events import Event
from app.services.job_queue import PermanentJobError
from app.services.webhooks import email_only_body, post

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("/email")
def get_email_settings(session: SessionDep) -> EmailSettingsOut:
    """The saved settings (or the defaults), and the placeholders they can use."""
    return _settings_out(session)


@router.put("/email")
def save_email_settings(
    session: SessionDep, user: CurrentUserDep, data: EmailSettingsData
) -> EmailSettingsOut:
    """Save them. An empty reply-to becomes the signed-in person's address."""
    email_settings.save(session, data, user.actor, user.email)
    session.commit()
    return _settings_out(session)


@router.post("/email/preview")
def preview_email(session: SessionDep, data: EmailSettingsData) -> EmailPreview:
    """How an alert would look with these (unsaved) settings, for a real invoice."""
    values = email_settings.sample_values(session)
    email = email_settings.write_email(data, values)
    return EmailPreview(
        subject=email.subject,
        text=email.text,
        sample=email_settings.describe_sample(values),
    )


@router.post("/email/test")
def send_test_email(session: SessionDep) -> dict[str, list[str]]:
    """Ask n8n to send a test email with the saved settings, right now."""
    if not settings.n8n_webhook_url:
        raise HTTPException(
            409, "Automations are off: N8N_WEBHOOK_URL is empty in the .env file."
        )
    data = email_settings.load(session)
    if not data.recipients:
        raise HTTPException(409, "Add at least one recipient and save first.")
    values = email_settings.sample_values(session, Event.TEST)
    email = email_settings.write_email(data, values)
    try:
        post(settings.n8n_webhook_url, json.dumps(email_only_body(email)).encode())
    except PermanentJobError as error:
        raise HTTPException(502, str(error)) from error
    except (urllib.error.URLError, OSError) as error:
        raise HTTPException(
            502, "Can't reach n8n. Check that it is running (docker compose up -d n8n)."
        ) from error
    return {"sent_to": data.recipients}


def _settings_out(session: Session) -> EmailSettingsOut:
    row = session.get(EmailSettings, SETTINGS_ID)
    return EmailSettingsOut(
        **email_settings.load(session).model_dump(),
        updated_at=row.updated_at if row else None,
        updated_by=row.updated_by if row else None,
        placeholders=[
            Placeholder(name=name, description=description)
            for name, description in PLACEHOLDERS.items()
        ],
        standard_details_template=STANDARD_DETAILS_TEMPLATE,
        automations_enabled=bool(settings.n8n_webhook_url),
    )
