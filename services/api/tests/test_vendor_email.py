"""AI-drafted emails to the vendor: facts from the case, no invented numbers."""

from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.llm.email import EmailDraft, build_email_prompt
from app.models import MatchCase
from app.services.matching import update_matches
from app.services.vendor_email import facts_for_case, numbers_in
from factories import TEST_USER, add_three_way_set
from fakes import FakeEmailWriter


def checked_case(session: Session, *, received: str) -> MatchCase:
    _, _, invoice = add_three_way_set(
        session, ordered="10", received=received, billed="10"
    )
    update_matches(session, invoice)
    return invoice.match_case


def draft(client: TestClient, case: MatchCase):
    return client.post(f"/api/match-cases/{case.id}/vendor-email")


def test_numbers_are_compared_as_values() -> None:
    assert numbers_in("Total €1,062.83 for 10 boxes (CPF-15), 5% off.") == {
        Decimal("1062.83"),
        Decimal("10"),
        Decimal("5"),
    }
    assert numbers_in("Invoice INV-5A7B, PO-2026-0007") == set()  # codes, not values
    assert Decimal("10.000") in numbers_in("billed 10")


def test_the_ai_gets_the_rules_problems_as_facts(session: Session) -> None:
    case = checked_case(session, received="8")

    facts = facts_for_case(case, "Sara")

    assert facts.problems == ["A-1: billed 10, but only 8 received."]
    assert facts.invoice_number == case.invoice.document_number
    assert facts.total == "EUR 50.00"
    prompt = build_email_prompt(facts)
    assert "A-1: billed 10, but only 8 received." in prompt
    assert "Do not add any number" in prompt


def test_draft_an_email(
    client: TestClient, session: Session, fake_email_writer: FakeEmailWriter
) -> None:
    case = checked_case(session, received="8")

    response = draft(client, case)

    assert response.status_code == 200
    assert case.invoice.document_number in response.json()["subject"]
    assert "only 8 received" in response.json()["body"]
    assert fake_email_writer.facts.sender_name == TEST_USER.name  # who is signed in


def test_a_draft_with_an_invented_number_is_refused(
    client: TestClient, session: Session, fake_email_writer: FakeEmailWriter
) -> None:
    case = checked_case(session, received="8")
    fake_email_writer.draft = EmailDraft(
        subject="Invoice problem",
        body="We will pay 8 boxes and expect a 5% discount on the rest.",
    )

    response = draft(client, case)

    assert response.status_code == 502
    assert "(5)" in response.json()["detail"]


def test_nothing_to_raise_without_problems(
    client: TestClient, session: Session, fake_email_writer: FakeEmailWriter
) -> None:
    case = checked_case(session, received="10")

    assert draft(client, case).status_code == 409
    assert fake_email_writer.calls == 0


def test_busy_ai(
    client: TestClient, session: Session, fake_email_writer: FakeEmailWriter
) -> None:
    case = checked_case(session, received="8")
    fake_email_writer.error = RuntimeError("Gemini is temporarily unavailable")

    response = draft(client, case)

    assert response.status_code == 503
    assert "try again" in response.json()["detail"]
