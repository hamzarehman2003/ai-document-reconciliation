"""Email settings: saving, checking, previewing and the test email."""

import json
import urllib.error
import urllib.request
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import AuditAction, AuditEvent
from app.schemas.email_settings import EmailSettingsData
from app.services.email_settings import failure_email, sender_allowed
from factories import TEST_USER, use_email_settings
from fakes import FakeN8n

URL = "/api/settings/email"
N8N_URL = "http://n8n.test/webhook/invoiceiq-events"


@pytest.fixture(autouse=True)
def default_email_settings(session: Session) -> None:
    use_email_settings(session)


def settings_body(**changes: Any) -> dict[str, Any]:
    return {**EmailSettingsData().model_dump(), **changes}


def change_events(session: Session) -> list[AuditEvent]:
    query = select(AuditEvent).where(
        AuditEvent.action == AuditAction.SETTINGS_CHANGED,
        AuditEvent.actor_id == TEST_USER.id,
    )
    return list(session.scalars(query.order_by(AuditEvent.id)))


def test_the_page_gets_settings_and_placeholders(client: TestClient) -> None:
    body = client.get(URL).json()

    assert body["recipients"] == []
    assert body["notify_needs_review"] is True
    assert (
        body["subject_template"]
        == "{event_label}: invoice {invoice_number} from {vendor}"
    )
    assert "summary" in [placeholder["name"] for placeholder in body["placeholders"]]
    assert body["standard_details_template"].startswith("{summary}")


def test_saving_cleans_up_and_logs_what_changed(
    client: TestClient, session: Session
) -> None:
    before = len(change_events(session))
    response = client.put(
        URL,
        json=settings_body(
            recipients=[" AP-Lead@Example.com", "ap-lead@example.com", ""],
            intro="Hi team,",
        ),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["recipients"] == ["ap-lead@example.com"]
    assert body["reply_to"] == TEST_USER.email  # empty: the person who saved
    assert body["updated_by"] == TEST_USER.name
    [event] = change_events(session)[before:]
    assert event.details["changed"] == ["recipients", "reply_to", "intro"]


def test_saving_the_same_settings_again_logs_nothing(
    client: TestClient, session: Session
) -> None:
    body = settings_body(recipients=["ap-lead@example.com"], reply_to="a@b.com")
    client.put(URL, json=body)
    before = len(change_events(session))

    client.put(URL, json=body)

    assert len(change_events(session)) == before


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"recipients": ["not-an-address"]}, "Not an email address: not-an-address"),
        ({"intro": "Total: {totl}"}, "Unknown placeholder {totl}"),
        ({"allowed_senders": ["apex"]}, "Not an email address or domain: apex"),
        ({"subject_template": ""}, "at least 1 character"),
    ],
)
def test_wrong_settings_are_refused_with_a_reason(
    client: TestClient, changes: dict[str, Any], message: str
) -> None:
    response = client.put(URL, json=settings_body(**changes))

    assert response.status_code == 422
    assert message in json.dumps(response.json())


def test_the_preview_uses_the_unsaved_settings(client: TestClient) -> None:
    response = client.post(
        f"{URL}/preview",
        json=settings_body(intro="Hello from {vendor}", details_template="{total}"),
    )

    body = response.json()
    assert response.status_code == 200
    assert body["text"].startswith("Hello from ")
    assert body["sample"]  # which invoice it shows


class TestEmail:
    @pytest.fixture(autouse=True)
    def n8n_on(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(settings, "n8n_webhook_url", N8N_URL)
        monkeypatch.setattr(settings, "webhook_secret", SecretStr("secret"))

    def test_n8n_gets_only_an_email(
        self, client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        use_email_settings(session, recipients=["ap-lead@example.com"])
        n8n = FakeN8n()
        monkeypatch.setattr("urllib.request.urlopen", n8n)

        response = client.post(f"{URL}/test")

        assert response.json() == {"sent_to": ["ap-lead@example.com"]}
        [request] = n8n.requests
        body = json.loads(request.data)
        assert body["event"] == "test"
        assert body["email"]["to"] == ["ap-lead@example.com"]
        assert body["email"]["subject"].startswith("Test email: invoice ")

    def test_without_recipients_nothing_is_sent(self, client: TestClient) -> None:
        response = client.post(f"{URL}/test")

        assert response.status_code == 409
        assert "recipient" in response.json()["detail"]

    def test_n8n_being_down_is_explained(
        self, client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        use_email_settings(session, recipients=["ap-lead@example.com"])

        def refuse(request: urllib.request.Request, timeout: float) -> None:
            raise urllib.error.URLError("Connection refused")

        monkeypatch.setattr("urllib.request.urlopen", refuse)

        response = client.post(f"{URL}/test")

        assert response.status_code == 502
        assert "Can't reach n8n" in response.json()["detail"]


def test_the_test_email_needs_automations_switched_on(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "n8n_webhook_url", "")

    response = client.post(f"{URL}/test")

    assert response.status_code == 409
    assert "N8N_WEBHOOK_URL" in response.json()["detail"]


@pytest.mark.parametrize(
    ("allowed", "sender", "expected"),
    [
        ([], "anyone@anywhere.com", True),
        ([], None, True),
        (["apex.com"], "Apex Billing <billing@apex.com>", True),
        (["@apex.com"], "billing@APEX.com", True),
        (["apex.com"], "billing@notapex.com", False),
        (["apex.com"], "billing@mail.apex.com", False),
        (["billing@apex.com"], "billing@apex.com", True),
        (["billing@apex.com"], "sales@apex.com", False),
        (["apex.com"], None, False),
        (["apex.com"], "not an address", False),
    ],
)
def test_allowed_senders(
    allowed: list[str], sender: str | None, expected: bool
) -> None:
    data = EmailSettingsData(allowed_senders=allowed)

    assert sender_allowed(data, sender) is expected


def test_failure_email_tells_what_to_do() -> None:
    data = EmailSettingsData(recipients=["ap-lead@example.com"])

    email = failure_email(
        data,
        workflow="Email intake",
        node="Upload to InvoiceIQ",
        message="connect ECONNREFUSED",
        sender="billing@apex.com",
        subject="Invoice AOS-68878",
    )

    assert email is not None
    assert email.subject == "InvoiceIQ automation failed: Email intake"
    assert 'stopped at the step "Upload to InvoiceIQ"' in email.text
    assert 'email from billing@apex.com ("Invoice AOS-68878")' in email.text


def test_failure_email_needs_recipients() -> None:
    assert failure_email(EmailSettingsData(), "Email intake", None, "boom") is None
