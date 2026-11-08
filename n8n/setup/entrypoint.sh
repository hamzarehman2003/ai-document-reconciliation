#!/bin/sh
# Sets n8n up from .env on every start, then starts n8n as usual:
# 1. the owner login (N8N_OWNER_EMAIL / N8N_OWNER_PASSWORD), so there is no sign-up screen;
# 2. the credentials (mailbox, InvoiceIQ keys, Google service account);
# 3. the workflows in n8n/workflows, imported and published again only when they changed.
set -e

STATE=/home/node/.n8n/invoiceiq-workflows.sha256

if [ -n "$N8N_OWNER_EMAIL" ] && [ -n "$N8N_OWNER_PASSWORD" ]; then
  N8N_INSTANCE_OWNER_PASSWORD_HASH=$(node -e "
    const bcrypt = require('/usr/local/lib/node_modules/n8n/node_modules/bcryptjs');
    process.stdout.write(bcrypt.hashSync(process.env.N8N_OWNER_PASSWORD, 10));
  ")
  export N8N_INSTANCE_OWNER_MANAGED_BY_ENV=true
  export N8N_INSTANCE_OWNER_EMAIL="$N8N_OWNER_EMAIL"
  export N8N_INSTANCE_OWNER_FIRST_NAME="${N8N_OWNER_FIRST_NAME:-InvoiceIQ}"
  export N8N_INSTANCE_OWNER_LAST_NAME="${N8N_OWNER_LAST_NAME:-Admin}"
  export N8N_INSTANCE_OWNER_PASSWORD_HASH
  echo "[invoiceiq] owner login: $N8N_OWNER_EMAIL"
else
  echo "[invoiceiq] N8N_OWNER_EMAIL / N8N_OWNER_PASSWORD empty: create the login in the browser"
fi

node /setup/render.mjs

# A failed step is reported but never stops n8n from starting; it is tried again next start.
if [ "$(cat /tmp/invoiceiq/credentials.json)" != "[]" ]; then
  n8n import:credentials --input=/tmp/invoiceiq/credentials.json \
    || echo "[invoiceiq] WARNING: importing the credentials failed"
fi

if [ -z "$GMAIL_ADDRESS" ]; then
  # Without a mailbox the workflows can't work; an n8n set up by hand keeps its own.
  echo "[invoiceiq] GMAIL_ADDRESS is empty in .env: workflows not imported"
elif [ "$(cat "$STATE" 2>/dev/null)" != "$(cat /tmp/invoiceiq/workflows.sha256)" ]; then
  echo "[invoiceiq] importing workflows"
  ok=true
  n8n import:workflow --separate --input=/tmp/invoiceiq/workflows || ok=false
  while read -r id; do
    [ -n "$id" ] && { n8n publish:workflow --id="$id" || ok=false; }
  done < /tmp/invoiceiq/workflow-ids
  if [ "$ok" = true ]; then
    cp /tmp/invoiceiq/workflows.sha256 "$STATE"
  else
    echo "[invoiceiq] WARNING: importing or publishing a workflow failed"
  fi
else
  echo "[invoiceiq] workflows unchanged"
fi

rm -rf /tmp/invoiceiq  # the rendered credentials held secrets in plain text
exec /docker-entrypoint.sh "$@"
