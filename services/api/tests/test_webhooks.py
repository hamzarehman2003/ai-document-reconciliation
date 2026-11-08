"""The inbound webhook: automations like n8n upload documents with an API key."""

import base64
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import AuditAction, AuditEvent, Batch, Document, DocumentStatus
from factories import use_email_settings

KEY = "test-intake-key-1234567890"
PDF = "application/pdf"
URL = "/api/webhooks/inbound"


@pytest.fixture(autouse=True)
def intake_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "intake_api_key", SecretStr(KEY))


@pytest.fixture(autouse=True)
def default_email_settings(session: Session) -> None:
    use_email_settings(session)  # anyone may send, nobody gets alerts


def send(
    client: TestClient, pdf: bytes, key: str | None = KEY, **form: str
) -> tuple[int, dict]:
    headers = {"X-API-Key": key} if key else {}
    response = client.post(
        URL, headers=headers, files=[("files", ("inv.pdf", pdf, PDF))], data=form
    )
    return response.status_code, response.json()


def test_documents_from_an_email_go_through_the_normal_flow(
    client: TestClient, session: Session, make_pdf: Callable[[], bytes]
) -> None:
    status, body = send(
        client, make_pdf(), sender="billing@apex.com", subject="Invoice AOS-68878"
    )

    assert status == 201
    document = session.get(Document, body["results"][0]["document_id"])
    assert document.status is DocumentStatus.UPLOADED  # queued for the AI
    batch = session.get(Batch, document.batch_id)
    assert batch.name == "Email from billing@apex.com: Invoice AOS-68878"
    event = session.scalars(
        select(AuditEvent).where(
            AuditEvent.action == AuditAction.DOCUMENT_UPLOADED,
            AuditEvent.object_id == document.id,
        )
    ).one()
    assert (event.actor, event.actor_id) == ("n8n (email intake)", None)


def test_the_same_file_again_is_a_duplicate(
    client: TestClient, make_pdf: Callable[[], bytes]
) -> None:
    pdf = make_pdf()
    send(client, pdf)

    status, body = send(client, pdf)  # e.g. the same email read twice

    assert status == 400
    assert body["detail"]["results"][0]["outcome"] == "duplicate"


@pytest.mark.parametrize("key", [None, "wrong-key"], ids=["no-key", "wrong-key"])
def test_without_the_right_key_nothing_is_uploaded(
    client: TestClient, make_pdf: Callable[[], bytes], key: str | None
) -> None:
    status, _ = send(client, make_pdf(), key=key)

    assert status == 401


def test_switched_off_when_no_key_is_set(
    client: TestClient, make_pdf: Callable[[], bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "intake_api_key", SecretStr(""))

    status, _ = send(client, make_pdf(), key="")

    assert status == 503


def test_a_login_token_is_not_enough(
    client: TestClient, make_pdf: Callable[[], bytes]
) -> None:
    # The client is signed in as TEST_USER, but the webhook only accepts its key.
    status, _ = send(client, make_pdf(), key=None)

    assert status == 401


def last_event(session: Session, action: AuditAction) -> AuditEvent:
    query = select(AuditEvent).where(AuditEvent.action == action)
    return session.scalars(query.order_by(AuditEvent.id.desc())).first()


def test_a_sender_not_on_the_list_is_refused_and_logged(
    client: TestClient, session: Session, make_pdf: Callable[[], bytes]
) -> None:
    use_email_settings(session, allowed_senders=["apex.com"])
    batches = session.scalar(select(func.count(Batch.id)))

    status, body = send(
        client, make_pdf(), sender="Eve <eve@spam.example>", subject="Pay now"
    )

    assert status == 403
    assert "not on the allowed senders list" in body["detail"]
    assert session.scalar(select(func.count(Batch.id))) == batches
    event = last_event(session, AuditAction.EMAIL_SKIPPED)
    assert event.details == {"sender": "Eve <eve@spam.example>", "subject": "Pay now"}


def test_a_sender_on_the_list_gets_through(
    client: TestClient, session: Session, make_pdf: Callable[[], bytes]
) -> None:
    use_email_settings(session, allowed_senders=["apex.com"])

    status, _ = send(client, make_pdf(), sender="Apex <billing@apex.com>")

    assert status == 201


JSON_URL = "/api/webhooks/inbound-json"


def as_json_file(name: str, content: bytes) -> dict[str, str]:
    return {"filename": name, "content_base64": base64.b64encode(content).decode()}


def test_an_email_with_several_files_becomes_one_batch(
    client: TestClient, session: Session, make_pdf: Callable[[], bytes]
) -> None:
    response = client.post(
        JSON_URL,
        headers={"X-API-Key": KEY},
        json={
            "sender": "Apex <billing@apex.com>",
            "subject": "Invoice and delivery note",
            "files": [
                as_json_file("invoice.pdf", make_pdf()),
                as_json_file("delivery.pdf", make_pdf()),
            ],
        },
    )

    assert response.status_code == 201
    batch = session.get(Batch, response.json()["batch"]["id"])
    assert batch.name == "Email from Apex <billing@apex.com>: Invoice and delivery note"
    assert [document.filename for document in batch.documents] == [
        "invoice.pdf",
        "delivery.pdf",
    ]


def test_json_intake_checks_the_sender_and_the_key(
    client: TestClient, session: Session, make_pdf: Callable[[], bytes]
) -> None:
    use_email_settings(session, allowed_senders=["apex.com"])
    body = {"sender": "eve@spam.example", "files": [as_json_file("a.pdf", make_pdf())]}

    assert client.post(JSON_URL, json=body).status_code == 401
    assert (
        client.post(JSON_URL, headers={"X-API-Key": KEY}, json=body).status_code == 403
    )


def test_json_intake_refuses_content_that_is_not_base64(client: TestClient) -> None:
    body = {"files": [{"filename": "a.pdf", "content_base64": "not base64!"}]}

    response = client.post(JSON_URL, headers={"X-API-Key": KEY}, json=body)

    assert response.status_code == 422


ERROR_URL = "/api/webhooks/automation-error"
FAILURE = {
    "workflow": "Email intake",
    "node": "Upload to InvoiceIQ",
    "message": "connect ECONNREFUSED",
    "sender": "billing@apex.com",
    "subject": "Invoice AOS-68878",
}


def test_a_failed_automation_is_logged_and_gets_an_email(
    client: TestClient, session: Session
) -> None:
    use_email_settings(session, recipients=["ap-lead@example.com"])

    response = client.post(ERROR_URL, headers={"X-API-Key": KEY}, json=FAILURE)

    assert response.status_code == 200
    email = response.json()["email"]
    assert email["to"] == ["ap-lead@example.com"]
    assert email["subject"] == "InvoiceIQ automation failed: Email intake"
    event = last_event(session, AuditAction.AUTOMATION_FAILED)
    assert (event.actor, event.details["message"]) == ("n8n", "connect ECONNREFUSED")


def test_a_failed_automation_without_recipients_gets_no_email(
    client: TestClient, session: Session
) -> None:
    response = client.post(ERROR_URL, headers={"X-API-Key": KEY}, json=FAILURE)

    assert response.json() == {"email": None}


def test_reporting_a_failure_needs_the_key(client: TestClient) -> None:
    response = client.post(ERROR_URL, json=FAILURE)

    assert response.status_code == 401
