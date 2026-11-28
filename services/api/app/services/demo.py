"""Demo data: the committed sample documents and a clean demo workspace.

`data/samples/try/` is one invoice + PO + goods receipt for the "Try with sample
documents" button. `data/samples/seed/SET-*/` are the sets the demo seed loads
(`python -m app.demo`), one batch per set, as if they arrived by email.
All are generated, fictional documents.
"""

import shutil
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    AuditEvent,
    Batch,
    Job,
    MatchCase,
    MatchStatus,
    ReviewStatus,
)
from app.rules import Code
from app.services.audit import Actor
from app.services.review import Decision, decide
from app.services.uploads import IncomingFile
from app.storage import LocalStorage

TRY_FOLDER = "try"
SEED_FOLDER = "seed"
SAMPLE_BATCH_NAME = "Sample documents"

# A few decisions, so the review queue, exports and activity log aren't empty.
APPROVE_DESPITE = {
    Code.PRICE_MISMATCH: "Vendor confirmed the new price list; the PO will be updated."
}
REJECT_BECAUSE = {
    Code.VENDOR_MISMATCH: "Billed by a different company than the one we ordered "
    "from. Sent back to the vendor.",
}


def sample_files(folder: Path) -> list[IncomingFile]:
    """The PDFs in a samples folder, as if they had been uploaded."""
    return [
        IncomingFile(filename=path.name, content=path.read_bytes())
        for path in sorted(folder.glob("*.pdf"))
    ]


def try_samples() -> list[IncomingFile]:
    return sample_files(settings.samples_dir / TRY_FOLDER)


def seed_sets() -> list[Path]:
    """The seed set folders, in order (a duplicate comes after its original)."""
    return sorted(path for path in (settings.samples_dir / SEED_FOLDER).iterdir())


def wipe_workspace(session: Session, storage: LocalStorage) -> None:
    """Delete every batch, document, case, job and audit event, and the stored
    files. AI results stay in `extractions` (unlinked), so reloading the same
    files costs no AI calls. Does not commit."""
    session.execute(delete(MatchCase))
    session.execute(delete(Batch))  # documents and their data go with it
    session.execute(delete(Job))
    session.execute(delete(AuditEvent))
    if storage.root.exists():
        for item in storage.root.iterdir():
            if item.is_dir():
                shutil.rmtree(item)
            else:
                item.unlink()


def pending_cases(session: Session) -> list[MatchCase]:
    return list(
        session.scalars(
            select(MatchCase)
            .where(MatchCase.review_status == ReviewStatus.PENDING)
            .order_by(MatchCase.id)
        )
    )


def make_demo_decisions(
    session: Session, cases: list[MatchCase], reviewer: Actor
) -> dict[str, int]:
    """Approve the clean invoices, approve the first known price change with a
    note, and reject a wrong vendor; everything else stays waiting for review.
    Returns how many of each. Does not commit."""
    counts = {"approved": 0, "approved with a note": 0, "rejected": 0}
    for case in cases:
        codes = {discrepancy.code for discrepancy in case.discrepancies}
        if codes & REJECT_BECAUSE.keys():
            note = REJECT_BECAUSE[next(iter(codes & REJECT_BECAUSE.keys()))]
            decide(session, case, Decision.REJECT, reviewer, note)
            counts["rejected"] += 1
        elif case.status is MatchStatus.MATCHED:
            decide(session, case, Decision.APPROVE, reviewer)
            counts["approved"] += 1
        elif (
            codes
            and codes <= APPROVE_DESPITE.keys()
            and not case.waiting_for
            and counts["approved with a note"] == 0
        ):
            note = APPROVE_DESPITE[next(iter(codes))]
            decide(session, case, Decision.APPROVE, reviewer, note)
            counts["approved with a note"] += 1
    return counts
