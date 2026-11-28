"use client";

import { Fragment, useEffect, useState } from "react";
import { CircleAlert, CircleCheck } from "lucide-react";

import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  getMatchCaseLines,
  type LineCell,
  type LineComparison as Comparison,
  type LineRow,
} from "@/lib/api";
import { formatMoney, formatQuantity } from "@/lib/format";
import { cn } from "@/lib/utils";

/** The invoice value to highlight on the page when a row is clicked. */
const CELL_FIELDS: Record<LineCell, string> = {
  item: "sku",
  billed: "quantity",
  billed_price: "unit_price",
  billed_total: "line_total",
};

const FLAGGED = "bg-destructive/8 font-semibold text-destructive";

type Props = {
  caseId: number;
  /** Changes when the case is checked again: load the lines again. */
  updatedAt: string;
  onSelectField: (field: string) => void;
};

/** Each item ordered, received and billed side by side, with the wrong values marked. */
export function LineComparison({ caseId, updatedAt, onSelectField }: Props) {
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getMatchCaseLines(caseId)
      .then((loaded) => {
        if (cancelled) return;
        setComparison(loaded);
        setError(false);
      })
      .catch(() => {
        if (!cancelled) setError(true);
      });
    return () => {
      cancelled = true;
    };
  }, [caseId, updatedAt]);

  if (error) {
    return (
      <p className="text-sm text-muted-foreground">
        Couldn&apos;t load the line-by-line comparison.
      </p>
    );
  }
  if (comparison === null || comparison.rows.length === 0) {
    return null;
  }

  const missing = [
    !comparison.has_purchase_order && "purchase order",
    !comparison.has_goods_receipts && "goods receipt",
  ].filter(Boolean);

  return (
    <section className="flex flex-col gap-2">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <span className="eyebrow">3-way match, line by line</span>
        <span className="text-xs text-muted-foreground">
          Ordered on the PO · received on goods receipts · billed on the invoice
        </span>
      </div>
      {missing.length > 0 && (
        <p className="text-xs text-muted-foreground">
          No {missing.join(" or ")} yet. Its column fills in when it arrives.
        </p>
      )}
      <div className="overflow-x-auto rounded-md border bg-card">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-7" />
              <TableHead>SKU</TableHead>
              <TableHead>Description</TableHead>
              <TableHead className="text-right">Ordered</TableHead>
              <TableHead className="text-right">Received</TableHead>
              <TableHead className="text-right">Billed</TableHead>
              <TableHead className="text-right">Unit price</TableHead>
              <TableHead className="text-right">Amount</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {comparison.rows.map((row, index) => (
              <ComparisonRow key={index} row={row} onSelectField={onSelectField} />
            ))}
          </TableBody>
        </Table>
      </div>
    </section>
  );
}

function ComparisonRow({
  row,
  onSelectField,
}: {
  row: LineRow;
  onSelectField: (field: string) => void;
}) {
  const flagged = new Set(row.problems.map((problem) => problem.cell));
  const notBilled = row.billed === null;
  // Only a line checked against an order or receipt earns a check mark.
  const compared = row.ordered !== null || row.received !== null;
  const priceChanged =
    row.order_price !== null &&
    row.billed_price !== null &&
    Number(row.order_price) !== Number(row.billed_price);
  const position = row.invoice_position;

  function select() {
    if (position === null) return;
    const cell = row.problems[0]?.cell ?? "billed";
    onSelectField(`line_items.${position}.${CELL_FIELDS[cell]}`);
  }

  return (
    <Fragment>
      <TableRow
        onClick={select}
        className={cn(
          "numeric",
          position !== null && "cursor-pointer",
          notBilled && "text-muted-foreground",
          row.problems.length > 0 && "border-b-0",
        )}
      >
        <TableCell>
          {row.problems.length > 0 ? (
            <CircleAlert className="size-4 text-destructive" aria-label="Problem" />
          ) : (
            !notBilled &&
            compared && <CircleCheck className="size-4 text-success" aria-label="Matches" />
          )}
        </TableCell>
        <TableCell className={cn("text-xs", flagged.has("item") && FLAGGED)}>
          {row.sku ?? "—"}
        </TableCell>
        <TableCell className="max-w-64 truncate font-sans">
          {row.description}
          {notBilled && <span className="text-xs"> · not billed</span>}
        </TableCell>
        <TableCell className="text-right">{formatQuantity(row.ordered)}</TableCell>
        <TableCell className="text-right">{formatQuantity(row.received)}</TableCell>
        <TableCell className={cn("text-right", flagged.has("billed") && FLAGGED)}>
          {formatQuantity(row.billed)}
        </TableCell>
        <TableCell className={cn("text-right", flagged.has("billed_price") && FLAGGED)}>
          {formatMoney(row.billed_price ?? row.order_price, null)}
          {priceChanged && (
            <span className="block text-[0.6875rem] font-normal text-muted-foreground">
              PO {formatMoney(row.order_price, null)}
            </span>
          )}
        </TableCell>
        <TableCell className={cn("text-right", flagged.has("billed_total") && FLAGGED)}>
          {formatMoney(row.billed_total, null)}
        </TableCell>
      </TableRow>
      {row.problems.length > 0 && (
        <TableRow className="hover:bg-transparent">
          <TableCell />
          <TableCell colSpan={7} className="whitespace-normal pt-0 pb-2.5">
            {row.problems.map((problem, index) => (
              <span key={index} className="block text-xs text-destructive">
                {problem.message}
              </span>
            ))}
          </TableCell>
        </TableRow>
      )}
    </Fragment>
  );
}
