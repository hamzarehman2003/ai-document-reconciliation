# Recording the demo video

A 2–3 minute screen recording for Fiverr / Upwork. Every take starts from the same demo data,
so you can redo a take as often as you like.

## Before you record

1. Docker Desktop running, then `docker compose up -d db` (add `n8n` only if you show automations).
2. API, from `services/api`: `../../venv/Scripts/python -m uvicorn app.main:app --port 8001`
   (on this PC the API runs on **8011**, because 8001 is used by another app; `API_URL` in
   `apps/web/.env.local` must point at the same port).
3. **Reset the demo data** (worker stopped), from `services/api`:

   ```bash
   ../../venv/Scripts/python -m app.demo --yes
   ```

   About 40 seconds, no AI calls. It loads 16 invoice sets: 9 decided (7 clean ones approved, 1 price
   change approved with a note, 1 wrong vendor rejected), 6 flagged invoices waiting for a decision,
   1 waiting for its goods receipt. The sample set for the Upload step is *not* loaded, so it uploads
   fresh in the video.
4. Start the worker, from `services/api`: `../../venv/Scripts/python -m app.worker`
5. Web app in **production mode** (no Next.js badge, no pauses while pages compile), from `apps/web`:

   ```bash
   npm run build && npm run start
   ```

6. Browser: a clean window at 1920×1080 (or 1440×900), zoom 110%, bookmarks bar hidden, light
   theme (dark looks great too: the sun/moon button bottom left). **Log out** first, so the video
   can start on the login page.

To redo a take: stop the worker, run the reset again, start the worker, reload the browser.

## Shot list (about 2:30)

| Time | On screen | Say (roughly) |
|---|---|---|
| 0:00 | Login page → **Try the demo** → Overview | "Accounts payable teams check every invoice against the purchase order and what was actually delivered. InvoiceIQ does that automatically." Point at *Money at risk* and *Most common problems*. |
| 0:20 | **Upload** → **Try with sample documents** | "An invoice, its purchase order and the delivery note, as PDFs." The three rows go *Uploaded → Read by AI → 3-way match* in a few seconds. |
| 0:35 | The invoice row's verdict: *billed 24, but only 20 received* → **Open invoice** | "It found the problem on its own and says it in plain words." |
| 0:45 | **3-way match, line by line** table | "Ordered, received and billed side by side. The red cell is the problem." Click the red row: the value lights up on the PDF. "Every number links to where it is on the page." |
| 1:05 | **Draft email to vendor** | "One click drafts the email to the vendor. The AI only words it: every number is checked against the invoice." **Copy email**. |
| 1:20 | Note + **Approve** (or press **A**) | "A person decides. Approving an invoice with a problem needs a note, and it's all logged." |
| 1:30 | Press **J** a few times; stop on **CPF-24621** (a scan) | "Scans and phone photos work too." Click its red amount: highlighted on the crooked scan. |
| 1:50 | **Exports** → **Excel** | "Approved invoices go to Excel or CSV for the accounting system." Open the file briefly. |
| 2:00 | **Activity** | "Every upload, AI read, correction and decision, with who did it." |
| 2:10 | Back to **Overview** | Close with the measured results (below) and a call to action. |

**Accuracy you can quote** (from `docs/evaluation.md`; only these, and say they come from generated
test documents): 45 held-back documents including 11 scans; header fields read exactly right
99.7% (344/345); line values 100% (720/720); 3-way match found exactly the planted problems in
15 of 15 sets.

Good invoices to show after a reset: **CPF-84364** (billed 10, only 8 received), **AOS-98259**
(scan, price differs from the PO), **CPF-24621** (scan, line total doesn't add up), **SIP-78386**
(no PO number), **AOS-92397** (duplicate).

## Optional: automations (n8n)

Only if you want to show email → InvoiceIQ → Google Sheets. Set it up once, as in
`n8n/workflows/README.md` (Gmail app password, Google service account, the API key and webhook
secret from `.env`). On this PC, change the intake URL in the workflow to
`http://host.docker.internal:8011`.

If n8n is **not** set up, empty `N8N_WEBHOOK_URL` in `.env` (and restart the API and worker);
otherwise every approval or new problem leaves a failed `send_webhook` job behind.
