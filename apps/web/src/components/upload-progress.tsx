"use client";

import { Fragment, useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { ArrowRight, Circle, CircleCheck, CircleX, FileText, Loader2 } from "lucide-react";

import { Stamp } from "@/components/ledger/stamp";
import { VerdictBanner } from "@/components/review/verdict-banner";
import { Button } from "@/components/ui/button";
import {
  getDocument,
  getMatchCaseForInvoice,
  type DocumentDetail,
  type MatchCase,
  type UploadResult,
} from "@/lib/api";
import { DOC_TYPE_LABELS } from "@/lib/format";
import { cn } from "@/lib/utils";

const POLL_MS = 2000;
// After everything is read, look a few more times: a PO or receipt from the same
// upload can still turn an invoice's "waiting" into a full check.
const SETTLE_POLLS = 3;
const MAX_POLLS = 150; // about 5 minutes, then stop asking

type StepState = "done" | "active" | "pending" | "failed";
type Step = { label: string; state: StepState };

/** Each uploaded file moving through Uploaded → Read by AI → 3-way match, and for
 * invoices the verdict with a link to the invoice. */
export function UploadProgress({ results }: { results: UploadResult[] }) {
  const [documents, setDocuments] = useState<Record<number, DocumentDetail>>({});
  const [cases, setCases] = useState<Record<number, MatchCase>>({});

  useEffect(() => {
    const ids = results
      .map((result) => result.document_id ?? result.existing_document_id)
      .filter((id): id is number => id !== null);
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let polls = 0;
    let settle = SETTLE_POLLS;

    async function refresh() {
      polls += 1;
      const loaded = await Promise.all(ids.map((id) => getDocument(id).catch(() => null)));
      const invoices = loaded.filter(
        (document): document is DocumentDetail =>
          document?.status === "processed" && document.doc_type === "invoice",
      );
      const found = await Promise.all(
        invoices.map((invoice) => getMatchCaseForInvoice(invoice.id).catch(() => null)),
      );
      if (cancelled) return;

      setDocuments(Object.fromEntries(loaded.filter((d) => d !== null).map((d) => [d.id, d])));
      setCases(Object.fromEntries(found.filter((c) => c !== null).map((c) => [c.invoice_id, c])));

      const allRead = loaded.every(
        (document) => document && (document.status === "processed" || document.status === "failed"),
      );
      const allChecked = found.every((matchCase) => matchCase !== null);
      if (allRead && allChecked) settle -= 1;
      if (settle > 0 && polls < MAX_POLLS) timer = setTimeout(refresh, POLL_MS);
    }

    if (ids.length > 0) refresh();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [results]);

  return (
    <section className="flex flex-col gap-3">
      <span className="eyebrow">What happened to each file</span>
      <ul className="flex flex-col gap-3">
        {results.map((result, index) => {
          const id = result.document_id ?? result.existing_document_id;
          const document = id === null ? undefined : documents[id];
          return (
            <FileRow
              key={index}
              result={result}
              document={document}
              matchCase={document ? cases[document.id] : undefined}
            />
          );
        })}
      </ul>
    </section>
  );
}

function FileRow({
  result,
  document,
  matchCase,
}: {
  result: UploadResult;
  document: DocumentDetail | undefined;
  matchCase: MatchCase | undefined;
}) {
  const rejected = result.outcome === "rejected";
  return (
    <li className="flex flex-col gap-3 rounded-lg border bg-card p-4 shadow-paper">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <FileText className="size-4 shrink-0 text-muted-foreground" />
        <span className="min-w-0 truncate font-medium">{result.filename}</span>
        {result.outcome === "duplicate" && <Stamp>Already uploaded</Stamp>}
        {rejected && <Stamp tone="danger">Rejected</Stamp>}
        {document?.status === "processed" && (
          <span className="numeric text-sm text-muted-foreground sm:ml-auto">
            {describe(document)}
          </span>
        )}
      </div>

      {rejected ? (
        <p className="text-sm text-muted-foreground">{result.detail}</p>
      ) : (
        <Steps steps={steps(document, matchCase)} />
      )}

      {document?.status === "failed" && (
        <p className="text-sm text-destructive">
          {document.error_message ?? "This file couldn't be read."}
        </p>
      )}

      {matchCase && (
        <div className="flex flex-wrap items-center gap-3">
          <div className="min-w-0 flex-1">
            <VerdictBanner matchCase={matchCase} />
          </div>
          <Button asChild>
            <Link href={`/review/${matchCase.invoice_id}`}>
              Open invoice <ArrowRight />
            </Link>
          </Button>
        </div>
      )}
    </li>
  );
}

/** Where a file is: uploaded, read by the AI, and (for invoices) checked. */
function steps(document: DocumentDetail | undefined, matchCase: MatchCase | undefined): Step[] {
  const status = document?.status;
  const read: StepState =
    status === "processed" ? "done" : status === "failed" ? "failed" : "active";

  let check: Step = { label: "3-way match", state: "pending" };
  if (status === "processed" && document?.doc_type === "invoice") {
    check = { label: "3-way match", state: matchCase ? "done" : "active" };
  } else if (status === "processed" && document?.doc_type !== "unknown") {
    check = { label: "Ready for matching", state: "done" };
  } else if (status === "processed") {
    check = { label: "Not used for matching", state: "pending" };
  }

  return [
    { label: "Uploaded", state: "done" },
    { label: read === "active" ? "Reading with AI" : "Read by AI", state: read },
    check,
  ];
}

/** "Invoice AOS-98259 · Apex Office Supplies", "Goods receipt GRN-2026-0009 · for PO-2026-0009" */
function describe(document: DocumentDetail): string {
  const parts = [`${DOC_TYPE_LABELS[document.doc_type]} ${document.document_number ?? ""}`.trim()];
  if (document.doc_type === "goods_receipt" && document.po_reference) {
    parts.push(`for ${document.po_reference}`);
  } else if (document.vendor_name) {
    parts.push(document.vendor_name);
  }
  return parts.join(" · ");
}

const STEP_ICONS = {
  done: <CircleCheck className="size-4 text-success" />,
  active: <Loader2 className="size-4 animate-spin text-primary" />,
  pending: <Circle className="size-4 text-muted-foreground/50" />,
  failed: <CircleX className="size-4 text-destructive" />,
} satisfies Record<StepState, ReactNode>;

function Steps({ steps }: { steps: Step[] }) {
  return (
    <ol className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm">
      {steps.map((step, index) => (
        <Fragment key={step.label}>
          {index > 0 && (
            <li
              aria-hidden
              className={cn(
                "h-px w-6 sm:w-10",
                step.state === "pending" ? "bg-border" : "bg-success/40",
              )}
            />
          )}
          <li
            className={cn(
              "flex items-center gap-1.5",
              step.state === "pending" && "text-muted-foreground",
              step.state === "failed" && "text-destructive",
            )}
          >
            {STEP_ICONS[step.state]}
            {step.label}
          </li>
        </Fragment>
      ))}
    </ol>
  );
}
