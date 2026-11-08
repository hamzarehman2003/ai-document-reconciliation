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

## Automatic setup (recommended)
`docker compose up -d n8n` runs `n8n/setup/entrypoint.sh` before n8n starts, every time:

1. **Login**: with `N8N_OWNER_EMAIL` / `N8N_OWNER_PASSWORD` in `.env` there is no sign-up screen
   (this also resets the owner's email and password to those values).
2. **Credentials** (`n8n/setup/render.mjs`): IMAP + SMTP from `GMAIL_ADDRESS` / `GMAIL_APP_PASSWORD`,
   the two header keys from `INTAKE_API_KEY` / `WEBHOOK_SECRET`, Google from
   `n8n/secrets/google-service-account.json`. Missing values are skipped (n8n keeps what it has).
3. **Workflows**: the placeholders above are filled from `.env` (`INVOICEIQ_API_URL`, `INTAKE_MAILBOX`,
   `GMAIL_ADDRESS`, `ALERT_FALLBACK_EMAIL`, `GOOGLE_SHEET_ID`), then imported and published, but only
   when the result changed since the last start. Without a sheet the Sheets node is left out.
   While `GMAIL_ADDRESS` is empty no workflow is imported, so an n8n set up by hand is left alone.

Only the variables listed in `docker-compose.yml` reach n8n, never the whole `.env`. The log
(`docker logs invoiceiq-n8n`) shows `[invoiceiq]` lines for each step, never a secret.
Another provider than Gmail: set `IMAP_HOST`, `IMAP_PORT`, `IMAP_SECURE`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURE`.

Changing a workflow file or a value above and restarting n8n replaces the workflows in n8n, including
anything changed in the browser since. Right after such a change, an event in the first few seconds
after n8n starts may still run the previous version.

## Import by hand
Only needed without the automatic setup.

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

4. Without a sheet, delete the **Add or update the sheet row** node (n8n checks every node before a run).
5. Set **InvoiceIQ errors** as the error workflow of the other two (Workflow settings), then **Publish** all three.

## Google Sheets
Share the sheet with the service account (its `client_email`) as Editor. Its first row:
`Case ID, Approved at, Invoice, Vendor, Invoice date, Currency, Total, PO number, Approved by, Note, Problems, Link`.

## After setting up
In InvoiceIQ, open **Settings**: add the alert recipients and press **Send test email**.

## Editing a workflow
Edit it in n8n, export it (**Download**), and put the placeholders back in place of your own values
before committing. Keep the workflow ids: re-importing a file with the same id replaces the workflow.
