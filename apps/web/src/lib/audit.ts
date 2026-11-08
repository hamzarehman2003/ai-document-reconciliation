import type { AuditEvent } from "@/lib/api";

const STATUS_LABELS: Record<string, string> = {
  matched: "matched",
  needs_review: "needs review",
  waiting: "waiting for documents",
};

const FORMATS: Record<string, string> = { xlsx: "Excel", csv: "CSV" };

/** What a settings or automation event is about (they have no document). */
export function otherSubject(event: AuditEvent): string | null {
  const details = event.details;
  if (event.object_type === "settings") return "Settings";
  if (event.object_type !== "automation") return null;
  if (event.action === "email_skipped") {
    return [details.sender, details.subject].filter(Boolean).map(String).join(": ") || "Unknown sender";
  }
  return String(details.workflow ?? "n8n");
}

/** One sentence for an audit event, used in the invoice history and the Activity page.
 * `count` > 1 means several identical export events shown as one. */
export function describe(event: AuditEvent, count = 1): string {
  const details = event.details;
  switch (event.action) {
    case "document_uploaded":
      return "Uploaded";
    case "document_processed":
      return "Read by AI";
    case "document_failed":
      return `Processing failed: ${String(details.error ?? "")}`;
    case "field_corrected":
      return `Corrected ${String(details.field)}: ${String(details.old ?? "empty")} → ${String(details.new ?? "empty")}`;
    case "match_status_changed":
      return `3-way match: ${STATUS_LABELS[String(details.to)] ?? String(details.to)}`;
    case "case_approved":
      return "Approved for payment";
    case "case_rejected":
      return "Rejected";
    case "case_reopened":
      return "Reopened";
    case "decision_reset":
      return "Decision reset: the match result changed";
    case "case_exported":
      return `Exported ${count > 1 ? `${count} invoices ` : ""}to ${FORMATS[String(details.format)] ?? "a file"}`;
    case "settings_changed":
      return "Changed the email settings";
    case "email_skipped":
      return "Skipped an email: sender not on the allowed list";
    case "automation_failed":
      return `Automation failed: ${String(details.message ?? "")}`;
    default:
      return event.action;
  }
}
