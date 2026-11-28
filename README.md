# InvoiceIQ

AI invoice processing and 3-way matching. Upload invoices, purchase orders and receipts.
The AI extracts the data, the app matches the three documents, flags every mismatch with a
reason, and exports only approved records.

> Work in progress. Done so far: project foundations, demo dataset generator, database tables, upload API,
> background worker, AI extraction, OCR + click-to-highlight evidence, 3-way matching, human review (approve/reject,
> corrections) with an audit log, export and dashboard API, accuracy report, simple upload page.

## API

Interactive docs: http://localhost:8001/docs

| Method | Path | What it does |
|---|---|---|
| POST | `/api/batches` | Upload 1–20 PDF/PNG/JPEG files; each is checked, de-duplicated, stored and queued |
| POST | `/api/batches/sample` | Upload the built-in sample invoice, PO and goods receipt (the "Try with sample documents" button) |
| GET | `/api/batches` | Recent batches with document counts |
| GET | `/api/batches/{id}` | One batch with its documents |
| GET | `/api/documents/{id}` | One document with the data the AI read (type, number, vendor, dates, totals, line items) and where each value is on the page |
| GET | `/api/documents/{id}/file` | The original file |
| GET | `/api/documents/{id}/pages/{n}` | One page as an image, for the page viewer |
| POST | `/api/documents/{id}/reprocess` | Process a document again (uses the cache when the file was already read) |
| GET | `/api/jobs?status=…` | Background jobs: queued, running, done or failed, with attempts and last error |
| GET | `/api/match-cases?status=…&invoice_id=…` | 3-way match cases (one per invoice) with the problems found |
| GET | `/api/match-cases/{id}` | One case with its invoice, purchase order and goods receipt |
| GET | `/api/match-cases/{id}/lines` | The case line by line: each item ordered, received and billed, with the problems on its values |
| POST | `/api/match-cases/refresh` | Check every invoice again (after changing rules or tolerances) |
| POST | `/api/match-cases/{id}/vendor-email` | An AI-worded email asking the vendor about the problems (from the case's facts; never sent) |
| POST | `/api/match-cases/{id}/decision` | Approve (OK to pay), reject or reopen, with a note |
| PATCH | `/api/documents/{id}/fields` | Correct a value the AI misread; the 3-way match is checked again |
| GET | `/api/audit-events?document_id=…` | Everything that happened to a document and its match, and who did it |
| GET | `/api/exports/approved.xlsx` (or `.csv`) | Approved invoices for the accounting system; filters `date_from`, `date_to`, `vendor` |
| GET | `/api/dashboard` | Documents, match rate, money at risk per currency, top problems, AI usage, 14-day activity |

Uploads are processed by a separate **worker** process that takes jobs from a Postgres-backed queue
(`SELECT … FOR UPDATE SKIP LOCKED`), retries temporary failures with backoff (30 s, 60 s, 120 s) and marks
documents as failed with a reason when a file can't be processed. Several workers can run side by side.

**AI extraction:** each page is rendered to an image and sent to Google Gemini (Flash-Lite) together with the
PDF's text layer (scans have none and are read from the image). Gemini must answer in a strict JSON schema;
the answer is validated with Pydantic, amounts are stored as exact decimals, and every result is cached by file
checksum so the same file is never sent twice. The AI only reads. All checks are done by plain Python rules.

**Evidence (click-to-highlight):** every extracted value is located on the page, using the PDF's own words for
digital documents and **RapidOCR** (CPU, offline) for scans and photos. Each value is searched in all common
formats (`30706.76` → `€30,706.76` or `30.706,76 €`), and line-item values only within their own table row.
In the app, clicking a value highlights it on the page; values that can't be found are flagged for checking.

**3-way matching:** each invoice is linked to its purchase order (by PO number) and goods receipt, in any upload
order, and checked by plain Python rules (no AI): quantity billed vs received, price vs PO, items not on the PO,
line and invoice arithmetic, missing PO reference, vendor mismatch and duplicate invoices (deliveries split over
several goods receipts are added up). Matching runs as its own background job under a database lock, so documents
can be processed by several workers at once and in any order. Every problem is
explained in plain words ("CPF-15: billed 10, but only 8 received") and linked to the values on the page.
The rules are tested against 300 generated document sets, each of which must get exactly its injected mistake.

**Human review:** a person approves an invoice for payment or rejects it. Approving needs the PO and goods receipt,
and a note when the invoice has problems ("2 extra boxes arrive on Monday"). If the match result changes after a
decision, the decision is reset so nobody approves something they didn't see. Misread values can be corrected; the
correction is kept even if the AI reads the document again, and the match is re-checked automatically. Every action
(upload, AI read, correction, status change, approval) is written to an **audit log** with who did it and when.

**Email to the vendor:** on a flagged invoice, one click drafts a polite email to the vendor about
the problems (Gemini words it; the facts come from the rules). Any number in the draft that isn't in
those facts gets the draft refused, so the AI can't slip in an amount nobody checked. The reviewer edits
and copies it; nothing is sent automatically.

**Export and dashboard:** approved invoices download as Excel (an Invoices sheet and a Line items sheet, real
numbers and dates, frozen header, filters) or CSV, ready for an accounting system; invoices approved despite a
problem keep its code in the export. The dashboard endpoint gives the match rate (share of invoices that needed no
human), money at risk per currency, the most common problems and AI usage, all computed by the database.

## Measured accuracy

On 15 held-back generated sets (45 documents, 11 of them scans with no text layer), never used for tuning,
running the full pipeline (Gemini Flash-Lite → evidence → matching rules):

| What | Result |
|---|---|
| Document type (invoice / purchase order / goods receipt) | 100% (45/45) |
| Header fields read exactly right | 99.7% (344/345) |
| Line items found / line values right | 100% (270/270) / 100% (720/720) |
| Values located on the page for highlighting | 100% (digital and scanned) |
| 3-way match: sets with exactly the injected problems | 100% (15/15), no missed problems, no false alarms |
| AI time per document | median 4.2 s (95th percentile 9.6 s) |

The one mistake: an invoice dated `04/03/2026` in US format (3 April) was read as 4 March. Full details,
every mistake and the limits of the test are in [docs/evaluation.md](docs/evaluation.md). Reproduce with
`python -m app.evaluation` (from `services/api`).

## Tech stack
- **Web:** Next.js, TypeScript, Tailwind CSS, shadcn/ui, with a custom "Ledger" look (warm paper, ink,
  one forest-green accent; Fraunces, IBM Plex Sans and Plex Mono), light and dark mode, a ⌘K/Ctrl+K menu.
  All components are shown at `/design`.
- **API:** Python, FastAPI, SQLAlchemy
- **Database:** PostgreSQL (Docker)
- **AI:** Google Gemini

## Run locally

Requirements: Python 3.12, Node.js 20+, Docker Desktop. Full step-by-step guide with checks and
troubleshooting (also for AI coding agents): [SETUP.md](SETUP.md).

Login uses [Supabase Auth](https://supabase.com/auth) (free): create a project, and under
Authentication → Sign In / Providers → Email you can turn off "Confirm email" for instant sign-ups.

```bash
# 1. Settings
cp .env.example .env                      # add GEMINI_API_KEY and SUPABASE_URL
cp apps/web/.env.example apps/web/.env.local   # add the Supabase URL and publishable key

# 2. Database
docker compose up -d db

# 3. API  (http://localhost:8001/docs)
python -m venv venv
venv/Scripts/python -m pip install -r requirements.txt   # macOS/Linux: venv/bin/python
cd services/api
../../venv/Scripts/alembic upgrade head                  # create/update database tables
../../venv/Scripts/python -m uvicorn app.main:app --reload --port 8001

# 4. Worker, in a second terminal (processes uploaded documents)
cd services/api
../../venv/Scripts/python -m app.worker

# 5. Web app  (http://localhost:3001), in a third terminal
cd apps/web
npm install
npm run dev
```

## Email automation (n8n, free and local)

n8n (self-hosted, free) reads invoices from a mailbox and sends the alert emails. It sets itself
up from `.env` on every start, so on any computer it is:

1. In `.env`: `GMAIL_ADDRESS` + `GMAIL_APP_PASSWORD` (a Gmail
   [App password](https://myaccount.google.com/apppasswords)), `N8N_OWNER_EMAIL` + `N8N_OWNER_PASSWORD`
   (your n8n login), `INTAKE_API_KEY`, `WEBHOOK_SECRET` and
   `N8N_WEBHOOK_URL=http://localhost:5678/webhook/invoiceiq-events`. Optional: `GOOGLE_SHEET_ID` plus the
   key in `n8n/secrets/google-service-account.json` for a sheet of approved invoices.
2. `docker compose up -d n8n`: it creates the login, the credentials and the three workflows, and publishes them.
3. Start the API and the worker, then in the app open **Settings**: add who gets alerts, change the email's
   wording if you like, and press **Send test email**.

Email an invoice with its PDFs to the Gmail address: one batch appears on the Upload page a few seconds later.
Details, placeholders and how to edit a workflow: [n8n/workflows/README.md](n8n/workflows/README.md).

## Demo dataset

The 3-way match demo needs documents that belong together, so we generate them:
fictional purchase orders, goods receipts and invoices with deliberate mistakes
(overbilling, price changes, wrong totals, duplicates...) and a `truth.json` answer key per set.
About 30% of documents are saved as noisy "scans" with no text layer.

```bash
venv/Scripts/python -m scripts.generate_dataset --sets 50 --seed 42
# → data/generated/sets/SET-0001/{PO,GRN,INV}*.pdf + truth.json, and data/generated/manifest.json
```

All companies and documents are fictional.

## Demo data

`data/samples/` holds fictional generated documents that are committed: `try/` is the set behind the
**Try with sample documents** button, `seed/` the sets for a ready-made demo workspace. To reset the
workspace to that demo state (for a video take or a public demo), stop the worker and run:

```bash
cd services/api
../../venv/Scripts/python -m app.demo --yes   # deletes ALL documents, cases and activity first
```

It loads the seed sets, reads and matches them, and approves/rejects a few as the demo user
(`DEMO_USER_ID` / `DEMO_USER_NAME` in `.env`). AI results are cached by file and survive the reset,
so it makes no AI calls after the first time (about 40 seconds).

Recording the demo video (setup, reset between takes, shot list): [docs/demo-video.md](docs/demo-video.md).

## Checks

```bash
venv/Scripts/ruff format services scripts && venv/Scripts/ruff check services scripts
venv/Scripts/python -m pytest
cd apps/web && npm run lint
```
