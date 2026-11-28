"""The line-by-line view of a 3-way match (ordered / received / billed)."""

from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.rules import Code, DocumentData, LineData, check_invoice
from app.services.comparison import Cell, LineProblem, compare_lines
from app.services.matching import update_matches
from factories import add_three_way_set


def line(position: int, sku: str, quantity: str, price: str = "5.00") -> LineData:
    total = Decimal(quantity) * Decimal(price)
    return LineData(
        position, sku, f"Item {sku}", Decimal(quantity), Decimal(price), total
    )


def document(document_id: int, *lines: LineData) -> DocumentData:
    return DocumentData(document_id, f"DOC-{document_id}", "Apex", lines=list(lines))


def problems_from_rules(
    invoice: DocumentData, order: DocumentData | None, receipts: list[DocumentData]
) -> list[LineProblem]:
    """What the rules find, as saved on a case (only refs on the invoice)."""
    return [
        LineProblem(ref.field, finding.code, finding.message)
        for finding in check_invoice(invoice, order, receipts, [])
        for ref in finding.references
        if ref.document_id == invoice.document_id
    ]


def compare(
    invoice: DocumentData, order: DocumentData | None, receipts: list[DocumentData]
):
    return compare_lines(
        invoice, order, receipts, problems_from_rules(invoice, order, receipts)
    )


def test_lines_are_paired_by_sku_whatever_the_order() -> None:
    invoice = document(1, line(1, "A-1", "10"), line(2, "B-2", "4", "2.50"))
    order = document(2, line(1, "B-2", "4", "2.50"), line(2, "A-1", "10"))
    receipt = document(3, line(1, "A-1", "10"), line(2, "B-2", "4"))

    rows = compare(invoice, order, [receipt])

    assert [(r.sku, r.ordered, r.received, r.billed) for r in rows] == [
        ("A-1", Decimal("10"), Decimal("10"), Decimal("10")),
        ("B-2", Decimal("4"), Decimal("4"), Decimal("4")),
    ]
    assert [row.invoice_position for row in rows] == [1, 2]
    assert all(row.problems == [] for row in rows)


def test_overbilling_marks_the_billed_quantity() -> None:
    invoice = document(1, line(1, "A-1", "10"))
    rows = compare(
        invoice, document(2, line(1, "A-1", "10")), [document(3, line(1, "A-1", "8"))]
    )

    assert rows[0].received == Decimal("8")
    assert [(p.cell, p.code) for p in rows[0].problems] == [
        (Cell.BILLED, Code.QTY_EXCEEDS_RECEIVED)
    ]
    assert rows[0].problems[0].message == "A-1: billed 10, but only 8 received."


def test_price_change_marks_the_billed_price() -> None:
    invoice = document(1, line(1, "A-1", "10", "5.25"))
    rows = compare(invoice, document(2, line(1, "A-1", "10", "5.00")), [])

    assert (rows[0].order_price, rows[0].billed_price) == (
        Decimal("5.00"),
        Decimal("5.25"),
    )
    assert [p.cell for p in rows[0].problems] == [Cell.BILLED_PRICE]


def test_receipts_of_a_split_delivery_are_added_up() -> None:
    invoice = document(1, line(1, "A-1", "10"))
    receipts = [document(3, line(1, "A-1", "6")), document(4, line(1, "A-1", "4"))]

    rows = compare(invoice, document(2, line(1, "A-1", "10")), receipts)

    assert rows[0].received == Decimal("10")
    assert rows[0].problems == []


def test_item_not_on_the_po_and_item_not_billed_get_their_own_rows() -> None:
    invoice = document(1, line(1, "A-1", "10"), line(2, "X-9", "1"))
    order = document(2, line(1, "A-1", "10"), line(2, "C-3", "5"))

    rows = compare(invoice, order, [document(3, line(1, "A-1", "10"))])

    by_sku = {row.sku: row for row in rows}
    assert [row.sku for row in rows] == ["A-1", "X-9", "C-3"]  # invoice lines first
    assert by_sku["X-9"].ordered is None
    assert Cell.ITEM in [p.cell for p in by_sku["X-9"].problems]
    assert (by_sku["C-3"].ordered, by_sku["C-3"].billed) == (Decimal("5"), None)
    assert by_sku["C-3"].received == Decimal("0")  # receipts are in, none arrived


def test_columns_stay_empty_until_the_po_and_receipt_arrive() -> None:
    rows = compare(document(1, line(1, "A-1", "10")), None, [])

    assert (rows[0].ordered, rows[0].received, rows[0].billed) == (
        None,
        None,
        Decimal("10"),
    )


def test_line_total_problem_marks_the_amount() -> None:
    wrong = LineData(1, "A-1", "Item", Decimal("2"), Decimal("5.00"), Decimal("11.00"))
    rows = compare(document(1, wrong), None, [])

    assert [p.cell for p in rows[0].problems] == [Cell.BILLED_TOTAL]


def test_lines_api(client: TestClient, session: Session) -> None:
    _, _, invoice = add_three_way_set(session, ordered="10", received="8", billed="10")
    update_matches(session, invoice)

    response = client.get(f"/api/match-cases/{invoice.match_case.id}/lines")

    assert response.status_code == 200
    body = response.json()
    assert body["has_purchase_order"] and body["has_goods_receipts"]
    [row] = body["rows"]
    assert row["sku"] == "A-1"
    assert [Decimal(row[key]) for key in ("ordered", "received", "billed")] == [
        10,
        8,
        10,
    ]
    assert [(p["cell"], p["code"]) for p in row["problems"]] == [
        ("billed", "QTY_EXCEEDS_RECEIVED")
    ]


def test_lines_api_unknown_case(client: TestClient) -> None:
    assert client.get("/api/match-cases/999999999/lines").status_code == 404
