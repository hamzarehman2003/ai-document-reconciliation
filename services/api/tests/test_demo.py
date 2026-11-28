"""Demo data: sample documents, the workspace reset and the AI cache surviving it."""

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.llm.prompt import PROMPT_VERSION
from app.models import (
    AuditEvent,
    Batch,
    Document,
    DocumentType,
    Extraction,
    MatchCase,
    ReviewStatus,
)
from app.services.dashboard import ai_stats
from app.services.demo import (
    make_demo_decisions,
    seed_sets,
    try_samples,
    wipe_workspace,
)
from app.services.extraction import extract_document, find_cached_extraction
from app.services.matching import update_matches
from app.storage import LocalStorage
from factories import SARA, add_document, add_three_way_set, unique
from fakes import FakeExtractor, sample_extraction


def add_extraction(session: Session, document: Document) -> Extraction:
    extraction = Extraction(
        document=document,
        checksum=document.checksum,
        model="test-model",
        prompt_version=PROMPT_VERSION,
        data=sample_extraction().model_dump(mode="json"),
        duration_ms=1000,
    )
    session.add(extraction)
    session.flush()
    return extraction


def test_the_ai_cache_outlives_a_deleted_document(session: Session) -> None:
    document = add_document(session, DocumentType.INVOICE, unique("INV"), quantity="1")
    extraction = add_extraction(session, document)
    read_before = ai_stats(session).documents_read
    checksum = document.checksum

    session.execute(delete(Batch).where(Batch.id == document.batch_id))
    session.expire_all()

    assert session.get(Extraction, extraction.id).document_id is None
    assert find_cached_extraction(session, checksum) is not None
    # The dashboard only counts documents that still exist.
    assert ai_stats(session).documents_read == read_before - 1


def test_the_same_file_after_a_reset_takes_over_the_cached_reading(
    session: Session, storage: LocalStorage, fake_extractor: FakeExtractor
) -> None:
    old = add_document(session, DocumentType.INVOICE, unique("INV"), quantity="1")
    extraction = add_extraction(session, old)
    checksum = old.checksum
    session.execute(delete(Batch).where(Batch.id == old.batch_id))
    session.expire_all()
    again = add_document(session, DocumentType.UNKNOWN, unique("NEW"), quantity="1")
    again.checksum = checksum

    extract_document(session, storage, again)
    session.flush()

    assert fake_extractor.calls == 0  # read from the cache, not the AI

    assert session.get(Extraction, extraction.id).document_id == again.id
    assert again.doc_type is DocumentType.INVOICE  # read from the cached answer


def test_wipe_keeps_only_the_ai_cache(session: Session, storage: LocalStorage) -> None:
    _, _, invoice = add_three_way_set(session, ordered="5", received="5", billed="5")
    add_extraction(session, invoice)
    update_matches(session, invoice)
    storage.save("batches/1/file.pdf", b"%PDF")
    cached_before = session.scalar(select(func.count(Extraction.id)))

    wipe_workspace(session, storage)

    for table in (Batch, Document, MatchCase, AuditEvent):
        assert session.scalar(select(func.count()).select_from(table)) == 0
    assert session.scalar(select(func.count(Extraction.id))) == cached_before
    assert list(storage.root.iterdir()) == []


def test_demo_decisions(session: Session) -> None:
    _, _, clean = add_three_way_set(session, ordered="5", received="5", billed="5")
    order = add_document(
        session, DocumentType.PURCHASE_ORDER, unique("PO"), quantity="5"
    )
    wrong_vendor = add_document(
        session,
        DocumentType.INVOICE,
        unique("INV"),
        quantity="5",
        po_reference=order.document_number,
        vendor="Northfield Packaging Co.",
    )
    _, _, overbilled = add_three_way_set(session, ordered="5", received="4", billed="5")
    for invoice in (clean, wrong_vendor, overbilled):
        update_matches(session, invoice)
    cases = [clean.match_case, wrong_vendor.match_case, overbilled.match_case]

    counts = make_demo_decisions(session, cases, SARA)

    assert [case.review_status for case in cases] == [
        ReviewStatus.APPROVED,
        ReviewStatus.REJECTED,
        ReviewStatus.PENDING,  # left for a person to review in the demo
    ]
    assert wrong_vendor.match_case.review_note
    assert counts == {"approved": 1, "approved with a note": 0, "rejected": 1}


def test_sample_files_are_committed() -> None:
    assert sorted(file.filename[:3] for file in try_samples()) == ["GRN", "PO-", "SIP"]
    assert len(seed_sets()) >= 10
    assert all(len(list(folder.glob("*.pdf"))) >= 2 for folder in seed_sets())


def test_upload_the_sample_documents(client: TestClient) -> None:
    response = client.post("/api/batches/sample")

    # 201 the first time; 400 "already uploaded" if the dev database has them.
    assert response.status_code in (201, 400)
    body = response.json()
    results = (
        body["results"] if response.status_code == 201 else body["detail"]["results"]
    )
    assert len(results) == 3
    assert {result["outcome"] for result in results} <= {"accepted", "duplicate"}
