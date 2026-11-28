// Prepares n8n from environment variables (set in docker-compose.yml from .env):
// - credentials.json: the IMAP/SMTP mailbox, the InvoiceIQ keys and the Google
//   service account, with the fixed ids the workflows point at;
// - workflows/*.json: the files in n8n/workflows with their __PLACEHOLDERS__ filled in.
// Credentials whose values are missing are left out (n8n keeps what it has).
// Never prints a secret.
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const WORKFLOWS_IN = "/workflows";
const GOOGLE_KEY_FILE = "/secrets/google-service-account.json";
const OUT = "/tmp/invoiceiq";

const env = (name, fallback = "") => (process.env[name] ?? "").trim() || fallback;
const flag = (name, fallback) => !["false", "0", "no"].includes(env(name, String(fallback)).toLowerCase());

const mailbox = env("GMAIL_ADDRESS");
const placeholders = {
  __INVOICEIQ_API_URL__: env("INVOICEIQ_API_URL", "http://host.docker.internal:8001").replace(/\/+$/, ""),
  __INTAKE_MAILBOX__: env("INTAKE_MAILBOX", "INBOX"),
  __GMAIL_ADDRESS__: mailbox || "invoiceiq@example.com",
  __ALERT_FALLBACK_EMAIL__: env("ALERT_FALLBACK_EMAIL", mailbox || "invoiceiq@example.com"),
  __GOOGLE_SHEET_ID__: env("GOOGLE_SHEET_ID"),
};

function credentials() {
  const list = [];
  const skipped = [];
  const add = (id, name, type, data, ready, why) => {
    if (ready) list.push({ id, name, type, data });
    else skipped.push(`${name} (${why})`);
  };
  const password = env("GMAIL_APP_PASSWORD");
  const hasMailbox = Boolean(mailbox && password);
  add("RNqxdhHqPBY2s8th", "IMAP account", "imap", {
    user: mailbox,
    password,
    host: env("IMAP_HOST", "imap.gmail.com"),
    port: Number(env("IMAP_PORT", "993")),
    secure: flag("IMAP_SECURE", true),
    allowUnauthorizedCerts: false,
  }, hasMailbox, "GMAIL_ADDRESS / GMAIL_APP_PASSWORD empty");
  add("yLrMIIW6WvIlXKVw", "SMTP account", "smtp", {
    user: mailbox,
    password,
    host: env("SMTP_HOST", "smtp.gmail.com"),
    port: Number(env("SMTP_PORT", "465")),
    secure: flag("SMTP_SECURE", true),
    disableStartTls: false,
  }, hasMailbox, "GMAIL_ADDRESS / GMAIL_APP_PASSWORD empty");
  add("kFiaMCzmurx8Jg1g", "InvoiceIQ intake key", "httpHeaderAuth",
    { name: "X-API-Key", value: env("INTAKE_API_KEY") },
    Boolean(env("INTAKE_API_KEY")), "INTAKE_API_KEY empty");
  add("DexKX5xneqlbeOsU", "InvoiceIQ webhook secret", "httpHeaderAuth",
    { name: "X-Webhook-Secret", value: env("WEBHOOK_SECRET") },
    Boolean(env("WEBHOOK_SECRET")), "WEBHOOK_SECRET empty");

  let google = null;
  if (existsSync(GOOGLE_KEY_FILE)) {
    try {
      google = JSON.parse(readFileSync(GOOGLE_KEY_FILE, "utf8"));
    } catch {
      skipped.push("Google Service Account account (key file is not valid JSON)");
    }
  }
  add("qX59E3LZEk8zoluB", "Google Service Account account", "googleApi", {
    email: google?.client_email ?? "",
    privateKey: google?.private_key ?? "",
    region: "us-central1",
  }, Boolean(google?.client_email && google?.private_key), "no n8n/secrets/google-service-account.json");
  return { list, skipped };
}

/** Takes a node out and connects what led to it straight to what came after it. */
function removeNode(workflow, name) {
  const after = workflow.connections[name]?.main?.[0] ?? [];
  delete workflow.connections[name];
  for (const outputs of Object.values(workflow.connections)) {
    outputs.main = outputs.main.map((targets) =>
      targets.flatMap((target) => (target.node === name ? after : [target])),
    );
  }
  workflow.nodes = workflow.nodes.filter((node) => node.name !== name);
}

function workflows(sheetsReady) {
  const files = readdirSync(WORKFLOWS_IN).filter((file) => file.endsWith(".json")).sort();
  const hash = createHash("sha256");
  const ids = [];
  mkdirSync(join(OUT, "workflows"), { recursive: true });
  for (const file of files) {
    let text = readFileSync(join(WORKFLOWS_IN, file), "utf8");
    for (const [key, value] of Object.entries(placeholders)) {
      // JSON-escape the value: it is pasted inside JSON strings.
      text = text.split(key).join(JSON.stringify(value).slice(1, -1));
    }
    const workflow = JSON.parse(text);
    if (!sheetsReady) {
      // n8n checks every node before a run, so an unset sheet would break the workflow.
      for (const node of workflow.nodes.filter((n) => n.type === "n8n-nodes-base.googleSheets")) {
        removeNode(workflow, node.name);
      }
    }
    // n8n publishes the saved version with this id; reusing an id for new content
    // would keep the old content running. So the id comes from the content.
    delete workflow.versionId;
    const digest = createHash("sha256").update(JSON.stringify(workflow)).digest("hex");
    workflow.versionId = [8, 4, 4, 4, 12]
      .reduce((parts, size, index) => {
        const start = parts.join("").length;
        return [...parts, digest.slice(start, start + size)];
      }, [])
      .join("-");
    text = JSON.stringify(workflow, null, 2);
    ids.push(workflow.id);
    hash.update(text);
    writeFileSync(join(OUT, "workflows", file), text);
  }
  return { ids, checksum: hash.digest("hex") };
}

mkdirSync(OUT, { recursive: true });
const { list, skipped } = credentials();
writeFileSync(join(OUT, "credentials.json"), JSON.stringify(list));
const sheetsReady = Boolean(placeholders.__GOOGLE_SHEET_ID__ && existsSync(GOOGLE_KEY_FILE));
if (!sheetsReady) console.log("[invoiceiq] Google Sheets off (GOOGLE_SHEET_ID or key file missing)");
const { ids, checksum } = workflows(sheetsReady);
writeFileSync(join(OUT, "workflow-ids"), ids.join("\n") + "\n");
writeFileSync(join(OUT, "workflows.sha256"), checksum + "\n");

console.log(`[invoiceiq] credentials: ${list.map((c) => c.name).join(", ") || "none"}`);
if (skipped.length) console.log(`[invoiceiq] skipped: ${skipped.join("; ")}`);
console.log(`[invoiceiq] workflows: ${ids.length}, InvoiceIQ API at ${placeholders.__INVOICEIQ_API_URL__}`);
