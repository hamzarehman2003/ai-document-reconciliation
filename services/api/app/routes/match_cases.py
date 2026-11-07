"""3-way match cases: one per invoice, with the problems found."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.auth import CurrentUserDep
from app.db import SessionDep
from app.models import MatchCase, MatchStatus
from app.schemas.match import (
    DecisionRequest,
    LineComparisonOut,
    MatchCaseDetail,
    MatchCaseOut,
)
from app.services.matching import lock_matching, match_all
from app.services.review import NoteRequiredError, ReviewNotAllowedError, decide

router = APIRouter(prefix="/api/match-cases", tags=["match cases"])


@router.get("")
def list_match_cases(
    session: SessionDep,
    status: MatchStatus | None = None,
    invoice_id: int | None = None,
    limit: int = 50,
) -> list[MatchCaseOut]:
    """Recently checked invoices first. Optionally one status or one invoice."""
    query = (
        select(MatchCase)
        # Load related rows in a few queries, not one query per case.
        .options(
            selectinload(MatchCase.invoice),
            selectinload(MatchCase.goods_receipts),
            selectinload(MatchCase.discrepancies),
        )
        .order_by(MatchCase.updated_at.desc())
        .limit(min(limit, 200))
    )
    if status is not None:
        query = query.where(MatchCase.status == status)
    if invoice_id is not None:
        query = query.where(MatchCase.invoice_id == invoice_id)
    return [MatchCaseOut.from_case(case) for case in session.scalars(query)]


@router.get("/{case_id}")
def get_match_case(session: SessionDep, case_id: int) -> MatchCaseDetail:
    case = session.get(MatchCase, case_id)
    if case is None:
        raise HTTPException(404, "Match case not found.")
    return MatchCaseDetail.from_case(case)


@router.get("/{case_id}/lines")
def get_match_case_lines(session: SessionDep, case_id: int) -> LineComparisonOut:
    """Each item ordered, received and billed, with the problems on its values."""
    case = session.get(MatchCase, case_id)
    if case is None:
        raise HTTPException(404, "Match case not found.")
    return LineComparisonOut.from_case(case)


@router.post("/{case_id}/decision")
def decide_match_case(
    session: SessionDep, user: CurrentUserDep, case_id: int, request: DecisionRequest
) -> MatchCaseOut:
    """Approve (OK to pay), reject, or reopen. A note is needed for rejections and
    for approving an invoice that has problems."""
    lock_matching(session)  # the case can't be re-checked halfway through a decision
    case = session.get(MatchCase, case_id)
    if case is None:
        raise HTTPException(404, "Match case not found.")
    try:
        decide(session, case, request.decision, user.actor, request.note)
    except ReviewNotAllowedError as error:
        raise HTTPException(409, str(error)) from error
    except NoteRequiredError as error:
        raise HTTPException(422, str(error)) from error
    session.commit()
    session.refresh(case)
    return MatchCaseOut.from_case(case)


@router.post("/refresh")
def refresh_match_cases(session: SessionDep) -> dict[str, int]:
    """Check every processed invoice again (after changing rules or tolerances)."""
    lock_matching(session)  # never at the same time as the worker's matching
    counts = match_all(session)
    session.commit()
    return {status.value: count for status, count in counts.items()}
