"""Line by line: what was ordered, received and billed for each item of an invoice.

Lines are paired with the rules' own key (SKU, or description when there is no
SKU), and quantities of several goods receipts are added up the same way the
rules do it, so this table can't disagree with the problems found. Which cells
are wrong comes from the problems the rules saved, not from a second calculation.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum

from app.models import MatchCase
from app.rules import Code, DocumentData, LineData
from app.rules.checks import line_key
from app.services.matching import to_rules_data


class Cell(StrEnum):
    """The parts of a row a problem can point at."""

    ITEM = "item"  # the line itself, e.g. not on the purchase order
    BILLED = "billed"  # quantity on the invoice
    BILLED_PRICE = "billed_price"
    BILLED_TOTAL = "billed_total"


# Which cell a problem about an invoice line value belongs to.
FIELD_CELLS = {
    "quantity": Cell.BILLED,
    "unit_price": Cell.BILLED_PRICE,
    "line_total": Cell.BILLED_TOTAL,
}


@dataclass(frozen=True)
class LineProblem:
    """A problem the rules found on one invoice value, e.g. 'line_items.3.quantity'."""

    field: str
    code: Code
    message: str


@dataclass(frozen=True)
class CellProblem:
    cell: Cell
    code: Code
    message: str


@dataclass
class LineRow:
    """One item. None means "not known": no PO yet, no receipt yet, or not billed."""

    sku: str | None
    description: str
    invoice_position: int | None = None
    ordered: Decimal | None = None
    order_price: Decimal | None = None
    received: Decimal | None = None
    billed: Decimal | None = None
    billed_price: Decimal | None = None
    billed_total: Decimal | None = None
    problems: list[CellProblem] = field(default_factory=list)


def compare_lines(
    invoice: DocumentData,
    purchase_order: DocumentData | None,
    receipts: list[DocumentData],
    problems: list[LineProblem],
) -> list[LineRow]:
    """Invoice lines first (in their order), then items ordered or received but not
    billed. Received quantities are only filled in once a goods receipt is in."""
    rows: list[LineRow] = []
    by_key: dict[str, LineRow] = {}

    def row_for(line: LineData) -> LineRow:
        key = line_key(line)
        if key not in by_key:
            by_key[key] = LineRow(sku=line.sku, description=line.description)
            rows.append(by_key[key])
        return by_key[key]

    for line in invoice.lines:
        row = row_for(line)
        row.invoice_position = line.position
        row.billed = line.quantity
        row.billed_price = line.unit_price
        row.billed_total = line.line_total

    if purchase_order is not None:
        for line in purchase_order.lines:
            row = row_for(line)
            row.ordered = line.quantity
            row.order_price = line.unit_price

    if receipts:
        received: dict[str, Decimal] = {}
        for receipt in receipts:
            for line in receipt.lines:
                row_for(line)
                key = line_key(line)
                received[key] = received.get(key, Decimal("0")) + (
                    line.quantity or Decimal("0")
                )
        for key, row in by_key.items():
            row.received = received.get(key, Decimal("0"))  # not received = 0

    attach_problems(rows, problems)
    return rows


def attach_problems(rows: list[LineRow], problems: list[LineProblem]) -> None:
    """Put each problem on the row of the invoice line it's about."""
    by_position = {
        row.invoice_position: row for row in rows if row.invoice_position is not None
    }
    for problem in problems:
        parts = problem.field.split(".")
        if len(parts) != 3 or parts[0] != "line_items" or not parts[1].isdigit():
            continue  # about the whole invoice (e.g. the total): not a line
        row = by_position.get(int(parts[1]))
        if row is not None:
            cell = FIELD_CELLS.get(parts[2], Cell.ITEM)
            row.problems.append(CellProblem(cell, problem.code, problem.message))


def case_lines(case: MatchCase) -> list[LineRow]:
    """The line-by-line view of a saved match case."""
    problems = [
        LineProblem(ref["field"], discrepancy.code, discrepancy.message)
        for discrepancy in case.discrepancies
        for ref in discrepancy.refs
        if ref.get("document_id") == case.invoice_id
    ]
    return compare_lines(
        to_rules_data(case.invoice),
        to_rules_data(case.purchase_order) if case.purchase_order else None,
        [to_rules_data(receipt) for receipt in case.goods_receipts],
        problems,
    )
