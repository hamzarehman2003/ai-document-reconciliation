# n8n workflows

Workflows for the n8n instance in `docker-compose.yml` (http://localhost:5678), exported as JSON.
InvoiceIQ writes every email itself (Settings page); n8n only receives, sends and stores.

| File | What it does |
|---|---|
| `email-intake.json` | New email → all its PDF/PNG/JPEG attachments in **one** upload (`POST /api/webhooks/inbound-json`, files as base64) → one batch, read by AI and 3-way matched. Network errors are retried 5 times. Fine and quiet: uploaded, sender not on the allowed list (403, shown in Activity), or every file already uploaded (400, all duplicates). Anything else → `POST /api/webhooks/automation-error` → the admins get an email; if InvoiceIQ can't be reached, the inbox owner gets one instead. Successful runs are not saved (they would hold the attachments again). |
| `invoiceiq-events.json` | InvoiceIQ sends `case.needs_review` / `case.approved` / `case.rejected` / `test` → if the event has an `email`, send it (to, reply-to, subject, text all from InvoiceIQ) → if approved, add or update the row in Google Sheets (by **Case ID**, so a re-approval doesn't add a duplicate). The webhook answers only after the last step, so a failure makes InvoiceIQ retry later. |
| `invoiceiq-errors.json` | Error workflow of the two above: any failed run → logged in InvoiceIQ (Activity → Automations) → email to the admins (or to the inbox owner if InvoiceIQ is down). |

## Placeholders

The files contain placeholders instead of values that differ per computer, so they can be committed:

| Placeholder | Value |
|---|---|
| `__INVOICEIQ_API_URL__` | InvoiceIQ API as seen from the n8n container, e.g. `http://host.docker.internal:8001` |
| `__INTAKE_MAILBOX__` | Mailbox (Gmail label) to read, e.g. `INBOX` or `InvoiceIQ` |
| `__GMAIL_ADDRESS__` | The mailbox n8n sends from |
| `__ALERT_FALLBACK_EMAIL__` | Who is told when InvoiceIQ itself can't be reached |
| `__GOOGLE_SHEET_ID__` | The sheet for approved invoices (the id in its URL) |

## Import by hand
1. Start n8n: `docker compose up -d n8n`, then open http://localhost:5678.
2. Replace the placeholders above in a copy of each file, then **Workflows → Import from file**.
3. Create the credentials it needs (they are never stored in these files):

| Credential | Used by | Values |
|---|---|---|
| **IMAP** | Email intake trigger | Gmail address + Gmail App password, `imap.gmail.com`, port 993, SSL |
| **SMTP** | All emails | Gmail address + App password, `smtp.gmail.com`, port 465, SSL |
| **Header Auth** `InvoiceIQ intake key` | Intake upload, error reports | name `X-API-Key`, value = `INTAKE_API_KEY` from `.env` |
| **Header Auth** `InvoiceIQ webhook secret` | Events → Webhook | name `X-Webhook-Secret`, value = `WEBHOOK_SECRET` from `.env` |
| **Google Service Account** | Events → Google Sheets | service account email + `private_key` from its JSON key file |

4. Google Sheets: share the sheet with the service account as Editor. Its first row:
   `Case ID, Approved at, Invoice, Vendor, Invoice date, Currency, Total, PO number, Approved by, Note, Problems, Link`.
   Without a sheet, delete the **Add or update the sheet row** node (n8n checks every node before a run).
5. Set **InvoiceIQ errors** as the error workflow of the other two (Workflow settings), then **Publish** all three.
6. In InvoiceIQ, open **Settings**: add the alert recipients and press **Send test email**.

## Editing a workflow
Edit it in n8n, export it (**Download**), and put the placeholders back in place of your own values
before committing. Keep the workflow ids: re-importing a file with the same id replaces the workflow.
