# Setting up InvoiceIQ on a new computer

Written for an AI coding agent (Claude Code, Codex) or a developer setting this repo up from a fresh clone.
Follow the steps in order and run each check before moving on. Project rules and conventions are in
`CLAUDE.md`; read it before changing code.

## 0. What the human has to provide

These are secret or per-person, are not in git, and an agent cannot create them. Ask the person for them
before starting, and never print, log or commit their contents:

| File | What it is | Where it comes from |
|---|---|---|
| `.env` (repo root) | API settings: `GEMINI_API_KEY`, `SUPABASE_URL`, `INTAKE_API_KEY`, `WEBHOOK_SECRET`, demo user, n8n/Gmail values | Copy from the old computer, or fill in `.env.example` |
| `apps/web/.env.local` | Web settings: Supabase URL + publishable key, demo account | Copy from the old computer, or fill in `apps/web/.env.example` |
| `n8n/secrets/google-service-account.json` | Optional: Google key for the "approved invoices" sheet | Copy from the old computer (only needed for n8n + Sheets) |

Copying the two env files from the old computer is the fastest path: the same Supabase project, Gemini key
and demo account keep working on any computer. Starting fresh instead needs a free Supabase project
(Authentication → Sign In / Providers → Email; turning off "Confirm email" allows instant sign-ups) and a
Gemini key from https://aistudio.google.com/apikey.

The app runs without n8n. If n8n won't be used, set `N8N_WEBHOOK_URL=` (empty) in `.env`.

## 1. Requirements

- Python **3.12** (the venv was built with 3.12.6)
- Node.js **20+** (developed on Node 24)
- Docker Desktop, running
- Git

Ports used: 5432 (Postgres), 8001 (API), 3001 (web), 5678 (n8n). The original computer already uses
3000 and 8000 for other projects, so this repo never uses those.

Commands below use Windows paths (`venv/Scripts/...`). On macOS/Linux use `venv/bin/...` instead.

## 2. Clone

```bash
git clone https://github.com/hamzarehman2003/ai-document-reconciliation.git
cd ai-document-reconciliation
```

Then put the files from step 0 in place.

## 3. Database

```bash
docker compose up -d db
docker compose ps          # invoiceiq-db should be "healthy"
```

## 4. Python API

Create the one virtual environment at the repo root (`venv/`; don't create others):

```bash
python -m venv venv
venv/Scripts/python -m pip install -r requirements.txt
cd services/api
../../venv/Scripts/alembic upgrade head     # create the tables
cd ../..
```

Check: `venv/Scripts/python -m pytest` should pass. Tests need the database from step 3, but never call
Gemini, Supabase or n8n (they're faked).

Start the API (keep it running):

```bash
cd services/api
../../venv/Scripts/python -m uvicorn app.main:app --reload --port 8001
```

Check: http://localhost:8001/api/health answers, and http://localhost:8001/docs opens.

## 5. Worker

In a second terminal (uploads are only processed while it runs):

```bash
cd services/api
../../venv/Scripts/python -m app.worker
```

## 6. Web app

In a third terminal:

```bash
cd apps/web
npm install
npm run dev
```

Check: http://localhost:3001 shows the login page. Signing in (or "Try the demo") leads to the dashboard.
`npm run lint` and `npx tsc --noEmit` should pass. Next.js here is v16 with breaking changes; read
`apps/web/AGENTS.md` before writing frontend code.

## 7. Demo data (optional)

Fill the workspace with the committed sample documents (`data/samples/seed/`). This **deletes all
documents, cases and activity**, so stop the worker first:

```bash
cd services/api
../../venv/Scripts/python -m app.demo --yes
```

On a new computer the AI cache is empty, so the first run sends each sample document to Gemini once
(a few minutes, and it uses free-tier quota). After that, resets make no AI calls.

The bigger generated dataset (for evaluation) is not in git; create it with:

```bash
venv/Scripts/python -m scripts.generate_dataset --sets 50 --seed 42
```

## 8. n8n email automation (optional)

Needs the n8n and Gmail values in `.env` (`N8N_OWNER_*`, `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD`,
`INTAKE_API_KEY`, `WEBHOOK_SECRET`, `N8N_WEBHOOK_URL`). Then:

```bash
docker compose up -d n8n
docker logs invoiceiq-n8n | grep invoiceiq    # shows each setup step
```

n8n creates its login, credentials and the three workflows from `.env` by itself. Details are in
`n8n/workflows/README.md`. In the app, open **Settings** → add alert recipients → **Send test email**.

## Troubleshooting

- **Port 5432 already in use:** another Postgres is running. Stop it, or map a different host port in
  `docker-compose.yml` and change `DATABASE_URL` in `.env` to match.
- **Login works in the browser but API calls return 401:** `SUPABASE_URL` in `.env` must be the same
  project as `NEXT_PUBLIC_SUPABASE_URL` in `apps/web/.env.local`.
- **Documents stay "queued":** the worker (step 5) isn't running.
- **Documents fail with an AI error:** check `GEMINI_API_KEY` in `.env`. Free-tier limits (429) are retried
  automatically.
- **`n8n/setup/entrypoint.sh` fails with `\r` errors:** the file got CRLF line endings. `.gitattributes`
  keeps `*.sh` as LF; re-checkout it with `git checkout -- n8n/setup/entrypoint.sh`.
