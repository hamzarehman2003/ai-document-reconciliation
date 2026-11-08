"""Outgoing webhooks: tell n8n when an invoice is approved or needs review."""

import json
import urllib.error
import urllib.request

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Job, MatchCase
from app.services.job_queue import PermanentJobError
from app.services.matching import update_matches
from app.services.webhooks import SEND_WEBHOOK_JOB, Event, event_body, send_webhook
from factories import VENDOR, add_three_way_set, use_email_settings
from fakes import FakeN8n

URL = "http://n8n.test/webhook/invoiceiq-events"
SECRET = "test-webhook-secret"


@pytest.fixture(autouse=True)
def webhook_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "n8n_webhook_url", URL)
    monkeypatch.setattr(settings, "webhook_secret", SecretStr(SECRET))


@pytest.fixture(autouse=True)
def default_email_settings(session: Session) -> None:
    use_email_settings(session)  # the defaults: no recipients, so no emails


def queued_events(session: Session, case: MatchCase) -> list[str]:
    jobs = session.scalars(
        select(Job)
        .where(Job.kind == SEND_WEBHOOK_JOB)
        .where(Job.payload["case_id"].as_integer() == case.id)
        .order_by(Job.id)
    )
    return [job.payload["event"] for job in jobs]


def matched_case(session: Session, billed: str = "8") -> MatchCase:
    _, _, invoice = add_three_way_set(
        session, ordered="10", received="8", billed=billed
    )
    update_matches(session, invoice)
    return invoice.match_case


def test_problems_found_queue_one_alert(session: Session) -> None:
    case = matched_case(session, billed="10")  # 10 billed, 8 received
    update_matches(session, case.invoice)  # checked again: still the same problem

    assert queued_events(session, case) == ["case.needs_review"]


def test_a_clean_match_sends_nothing(session: Session) -> None:
    case = matched_case(session)

    assert queued_events(session, case) == []


def test_approving_queues_an_event(client: TestClient, session: Session) -> None:
    case = matched_case(session)

    client.post(f"/api/match-cases/{case.id}/decision", json={"decision": "approve"})

    assert queued_events(session, case) == ["case.approved"]


def test_nothing_is_queued_when_switched_off(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "n8n_webhook_url", "")

    case = matched_case(session, billed="10")

    assert queued_events(session, case) == []


def test_the_message_has_what_a_sheet_row_or_alert_needs(session: Session) -> None:
    case = matched_case(session, billed="10")

    body = event_body(session, Event.CASE_NEEDS_REVIEW, case)

    assert body["event"] == "case.needs_review"
    assert body["vendor"] == "Apex Office Supplies"
    assert (body["currency"], body["total"]) == ("EUR", "50.00")
    assert body["verdict"] == "needs_review"
    assert body["summary"].startswith("Needs review: 1 problem.")
    assert [problem["code"] for problem in body["problems"]] == ["QTY_EXCEEDS_RECEIVED"]
    assert body["link"] == f"http://localhost:3001/review/{case.invoice_id}"
    assert body["email"] is None  # nobody to send it to
    json.dumps(body)  # everything can be sent as JSON


def test_the_message_carries_the_alert_email(session: Session) -> None:
    use_email_settings(
        session,
        recipients=["ap-lead@example.com"],
        reply_to="sara@example.com",
        intro="Hi, please look at {invoice_number}.",
        closing="Thanks, AP team",
    )
    case = matched_case(session, billed="10")

    email = event_body(session, Event.CASE_NEEDS_REVIEW, case)["email"]

    number = case.invoice.document_number
    assert email["to"] == ["ap-lead@example.com"]
    assert email["reply_to"] == "sara@example.com"
    assert email["subject"] == f"Needs review: invoice {number} from {VENDOR}"
    assert email["text"].startswith(f"Hi, please look at {number}.\n\nNeeds review:")
    assert email["text"].endswith("Thanks, AP team")


def test_events_switched_off_in_settings_send_no_email(session: Session) -> None:
    use_email_settings(session, recipients=["ap-lead@example.com"])  # approved: off
    case = matched_case(session)

    assert event_body(session, Event.CASE_APPROVED, case)["email"] is None


def test_rejecting_queues_an_event(client: TestClient, session: Session) -> None:
    case = matched_case(session)

    client.post(
        f"/api/match-cases/{case.id}/decision",
        json={"decision": "reject", "note": "Wrong delivery address."},
    )

    assert queued_events(session, case) == ["case.rejected"]


def test_the_worker_posts_the_event_with_the_secret(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    n8n = FakeN8n()
    monkeypatch.setattr("urllib.request.urlopen", n8n)
    case = matched_case(session)

    send_webhook(session, None, {"event": "case.approved", "case_id": case.id})

    [request] = n8n.requests
    assert request.full_url == URL
    assert request.get_header("X-webhook-secret") == SECRET
    assert json.loads(request.data)["event"] == "case.approved"


def test_a_wrong_address_is_not_retried(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("urllib.request.urlopen", FakeN8n(status=404))
    case = matched_case(session)

    with pytest.raises(PermanentJobError):
        send_webhook(session, None, {"event": "case.approved", "case_id": case.id})


def test_n8n_being_down_is_retried(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("urllib.request.urlopen", FakeN8n(status=503))
    case = matched_case(session)

    # A normal error: the job queue retries it later with backoff.
    with pytest.raises(urllib.error.HTTPError):
        send_webhook(session, None, {"event": "case.approved", "case_id": case.id})
