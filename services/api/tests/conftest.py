"""Shared test fixtures.

Database tests need Postgres running and `alembic upgrade head` applied.
Every test runs inside a transaction that is rolled back at the end, and
uploads go to a temporary folder, so nothing is left behind.
"""

from collections.abc import Callable, Iterator
from pathlib import Path
from uuid import uuid4

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.db import check_database, engine, get_session
from app.main import app
from app.models import Job, JobStatus
from app.storage import LocalStorage, get_storage
from app.worker import process_next_job
from factories import TEST_USER
from fakes import FakeEmailWriter, FakeExtractor


@pytest.fixture(autouse=True)
def fake_extractor(monkeypatch: pytest.MonkeyPatch) -> FakeExtractor:
    """Used by every test automatically, so tests never call the real AI."""
    fake = FakeExtractor()
    monkeypatch.setattr("app.services.extraction.get_extractor", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def fake_email_writer(monkeypatch: pytest.MonkeyPatch) -> FakeEmailWriter:
    """Used by every test automatically, so drafting emails never calls the AI."""
    fake = FakeEmailWriter()
    monkeypatch.setattr("app.services.vendor_email.get_email_writer", lambda: fake)
    return fake


@pytest.fixture
def session() -> Iterator[Session]:
    if not check_database():
        pytest.skip("Postgres is not running (docker compose up -d db)")
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(
            bind=connection, join_transaction_mode="create_savepoint"
        ) as db_session:
            yield db_session
        transaction.rollback()


@pytest.fixture
def storage(tmp_path: Path) -> LocalStorage:
    return LocalStorage(tmp_path / "uploads")


@pytest.fixture
def client(session: Session, storage: LocalStorage) -> Iterator[TestClient]:
    """An API client that uses the test session and temporary storage, signed in
    as TEST_USER."""
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_current_user] = lambda: TEST_USER
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def empty_queue(session: Session) -> None:
    """Hide jobs from the dev database, so a test only runs its own jobs.

    Happens inside the test transaction, so it is rolled back afterwards.
    """
    session.execute(
        update(Job)
        .where(Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]))
        .values(status=JobStatus.DONE)
    )


@pytest.fixture
def run_jobs(session: Session, storage: LocalStorage) -> Callable[[], int]:
    """Return a function that runs every job that is due, like the worker would."""

    def run() -> int:
        count = 0
        while process_next_job(session, storage) is not None:
            count += 1
        return count

    return run


@pytest.fixture
def make_pdf() -> Callable[[], bytes]:
    """Return a function that builds a small, unique one-page PDF."""

    def build() -> bytes:
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((72, 72), f"Test invoice {uuid4()}")
            return pdf.tobytes()

    return build
