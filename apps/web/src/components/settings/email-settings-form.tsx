"use client";

import { useEffect, useState, type ReactNode } from "react";
import { Loader2, Save, Send } from "lucide-react";
import { toast } from "sonner";

import { EmailPreview } from "@/components/settings/email-preview";
import { PlaceholderList } from "@/components/settings/placeholder-list";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import {
  getEmailSettings,
  previewEmail,
  saveEmailSettings,
  sendTestEmail,
  type EmailPreview as Preview,
  type EmailSettings,
  type EmailSettingsResponse,
} from "@/lib/api";
import { formatAge } from "@/lib/format";

/** The fields that can hold {placeholders}, and the id of each one's input. */
type TemplateField = "subject_template" | "intro" | "details_template" | "closing";
const FIELD_IDS: Record<TemplateField, string> = {
  subject_template: "subject",
  intro: "intro",
  details_template: "details",
  closing: "closing",
};

const EVENTS = [
  {
    key: "notify_needs_review",
    label: "An invoice needs review",
    hint: "Problems were found in the 3-way match.",
  },
  { key: "notify_approved", label: "An invoice is approved", hint: "OK to pay." },
  { key: "notify_rejected", label: "An invoice is rejected", hint: "With the reviewer's note." },
] as const;

/** Alert emails (who gets them and what they say) and who may email documents in. */
export function EmailSettingsForm() {
  const [saved, setSaved] = useState<EmailSettingsResponse | null>(null);
  const [draft, setDraft] = useState<EmailSettings | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  // Where a clicked placeholder goes: the last text field that had the cursor.
  const [lastField, setLastField] = useState<TemplateField>("intro");

  useEffect(() => {
    getEmailSettings()
      .then((response) => {
        setSaved(response);
        setDraft(editable(response));
      })
      .catch(() => setLoadError(true));
  }, []);

  // A fresh preview shortly after typing stops.
  useEffect(() => {
    if (draft === null) return;
    let current = true;
    const timer = setTimeout(() => {
      previewEmail(draft)
        .then((result) => {
          if (!current) return;
          setPreview(result);
          setPreviewError(null);
        })
        .catch((error: unknown) => {
          if (current) setPreviewError(message(error, "Couldn't show the preview."));
        });
    }, 400);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [draft]);

  if (loadError) {
    return (
      <p className="rounded-lg border bg-card p-4 text-sm text-muted-foreground">
        Couldn&apos;t load the settings. Is the API running? Reload the page to try again.
      </p>
    );
  }
  if (saved === null || draft === null) {
    return <Skeleton className="h-[36rem]" />;
  }

  const set = (change: Partial<EmailSettings>) =>
    setDraft((current) => (current ? { ...current, ...change } : current));
  const changed = JSON.stringify(draft) !== JSON.stringify(editable(saved));
  const customDetails = draft.details_template !== null;

  const templateProps = (field: TemplateField) => ({
    id: FIELD_IDS[field],
    onFocus: () => setLastField(field),
  });

  function insert(token: string) {
    const field = lastField === "details_template" && !customDetails ? "intro" : lastField;
    const element = document.getElementById(FIELD_IDS[field]) as
      | HTMLInputElement
      | HTMLTextAreaElement
      | null;
    const value = draft?.[field] ?? "";
    const start = element?.selectionStart ?? value.length;
    const end = element?.selectionEnd ?? value.length;
    set({ [field]: value.slice(0, start) + token + value.slice(end) });
    requestAnimationFrame(() => {
      element?.focus();
      element?.setSelectionRange(start + token.length, start + token.length);
    });
  }

  async function save() {
    if (!draft) return;
    setSaving(true);
    try {
      const response = await saveEmailSettings(draft);
      setSaved(response);
      setDraft(editable(response));
      toast.success("Settings saved.");
    } catch (error) {
      toast.error(message(error, "Couldn't save the settings."));
    } finally {
      setSaving(false);
    }
  }

  async function test() {
    setTesting(true);
    try {
      const result = await sendTestEmail();
      toast.success(`Test email sent to ${result.sent_to.join(", ")}.`);
    } catch (error) {
      toast.error(message(error, "Couldn't send the test email."));
    } finally {
      setTesting(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      {!saved.automations_enabled && (
        <Alert>
          <AlertTitle>Automations are switched off</AlertTitle>
          <AlertDescription>
            N8N_WEBHOOK_URL is empty in the .env file, so no emails are sent. You can still
            change and save the settings.
          </AlertDescription>
        </Alert>
      )}

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]">
        <div className="flex flex-col gap-6">
          <Panel
            title="Who gets alerts"
            description="Alerts are sent from the InvoiceIQ mailbox connected to n8n."
          >
            <Field
              id="recipients"
              label="Send alerts to"
              hint="Your admins or AP leads. One address per line, up to 10."
            >
              <Textarea
                id="recipients"
                className="numeric min-h-20 text-[0.8125rem]"
                value={draft.recipients.join("\n")}
                onChange={(event) => set({ recipients: event.target.value.split(/\n/) })}
                placeholder="ap-lead@yourcompany.com"
              />
            </Field>
            <Field
              id="reply-to"
              label="Replies go to"
              hint="When an admin answers an alert. Leave empty to use your own address."
            >
              <Input
                id="reply-to"
                className="numeric text-[0.8125rem]"
                value={draft.reply_to ?? ""}
                onChange={(event) => set({ reply_to: event.target.value || null })}
                placeholder="you@yourcompany.com"
              />
            </Field>
            <div className="flex flex-col gap-3">
              <span className="text-sm font-medium">Send an email when</span>
              {EVENTS.map((item) => (
                <div key={item.key} className="flex items-start gap-3">
                  <Switch
                    id={item.key}
                    className="mt-0.5"
                    checked={draft[item.key]}
                    onCheckedChange={(checked) => set({ [item.key]: checked })}
                  />
                  <Label htmlFor={item.key} className="flex flex-col items-start gap-0.5">
                    <span>{item.label}</span>
                    <span className="text-xs font-normal text-muted-foreground">{item.hint}</span>
                  </Label>
                </div>
              ))}
            </div>
          </Panel>

          <Panel
            title="What the email says"
            description="Add your own words before and after the invoice details, or write the details yourself."
          >
            <Field id="subject" label="Subject">
              <Input
                value={draft.subject_template}
                onChange={(event) => set({ subject_template: event.target.value })}
                {...templateProps("subject_template")}
              />
            </Field>
            <Field id="intro" label="Before the details" hint="Optional. For example a greeting.">
              <Textarea
                className="min-h-16"
                value={draft.intro}
                onChange={(event) => set({ intro: event.target.value })}
                placeholder="Hi team, this invoice needs a look before Friday's payment run."
                {...templateProps("intro")}
              />
            </Field>
            <div className="flex flex-col gap-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-sm font-medium">Invoice details</span>
                <Tabs
                  value={customDetails ? "custom" : "standard"}
                  onValueChange={(value) =>
                    set({
                      details_template:
                        value === "custom" ? saved.standard_details_template : null,
                    })
                  }
                >
                  <TabsList>
                    <TabsTrigger value="standard">Standard</TabsTrigger>
                    <TabsTrigger value="custom">Custom</TabsTrigger>
                  </TabsList>
                </Tabs>
              </div>
              {customDetails ? (
                <Textarea
                  aria-label="Invoice details"
                  className="numeric min-h-48 text-[0.8125rem]"
                  value={draft.details_template ?? ""}
                  onChange={(event) => set({ details_template: event.target.value })}
                  {...templateProps("details_template")}
                />
              ) : (
                <p className="text-xs text-muted-foreground">
                  The summary, invoice number, vendor, total, purchase order, problems and a link.
                  Lines without a value are left out.
                </p>
              )}
            </div>
            <Field id="closing" label="After the details" hint="Optional. For example a sign-off.">
              <Textarea
                className="min-h-16"
                value={draft.closing}
                onChange={(event) => set({ closing: event.target.value })}
                placeholder="Thanks, the AP team"
                {...templateProps("closing")}
              />
            </Field>
            <PlaceholderList placeholders={saved.placeholders} onInsert={insert} />
          </Panel>

          <Panel
            title="Email intake"
            description="Who may email invoices, purchase orders and receipts to the intake inbox."
          >
            <Field
              id="allowed-senders"
              label="Only accept documents from"
              hint="Addresses (billing@apex.com) or whole domains (apex.com), one per line. Empty = anyone. Other emails are skipped and shown in Activity."
            >
              <Textarea
                id="allowed-senders"
                className="numeric min-h-20 text-[0.8125rem]"
                value={draft.allowed_senders.join("\n")}
                onChange={(event) => set({ allowed_senders: event.target.value.split(/\n/) })}
                placeholder="apex.com"
              />
            </Field>
          </Panel>
        </div>

        <div className="flex flex-col gap-3 lg:sticky lg:top-20">
          <EmailPreview
            preview={preview}
            error={previewError}
            recipients={clean(draft.recipients)}
            replyTo={draft.reply_to}
          />
          <div className="flex flex-wrap items-center gap-2">
            <Button onClick={save} disabled={!changed || saving}>
              {saving ? <Loader2 className="animate-spin" /> : <Save />}
              Save
            </Button>
            <Button
              variant="outline"
              onClick={test}
              disabled={changed || testing || saved.recipients.length === 0}
            >
              {testing ? <Loader2 className="animate-spin" /> : <Send />}
              Send test email
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">
            {changed
              ? "You have unsaved changes. Save them to send a test email."
              : saved.updated_at
                ? `Saved by ${saved.updated_by ?? "someone"} ${formatAge(saved.updated_at)}.`
                : "Not saved yet: these are the defaults."}
          </p>
        </div>
      </div>
    </div>
  );
}

function Panel({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children: ReactNode;
}) {
  return (
    <section className="rounded-lg border bg-card shadow-paper">
      <header className="border-b px-4 py-3">
        <h2 className="eyebrow">{title}</h2>
        <p className="mt-1 text-sm text-muted-foreground">{description}</p>
      </header>
      <div className="flex flex-col gap-5 p-4">{children}</div>
    </section>
  );
}

function Field({
  id,
  label,
  hint,
  children,
}: {
  id: string;
  label: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      {children}
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

/** The part of the response a person can edit. */
function editable(response: EmailSettingsResponse): EmailSettings {
  return {
    recipients: response.recipients,
    reply_to: response.reply_to,
    notify_needs_review: response.notify_needs_review,
    notify_approved: response.notify_approved,
    notify_rejected: response.notify_rejected,
    subject_template: response.subject_template,
    intro: response.intro,
    details_template: response.details_template,
    closing: response.closing,
    allowed_senders: response.allowed_senders,
  };
}

function clean(values: string[]): string[] {
  return values.map((value) => value.trim()).filter(Boolean);
}

function message(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}
