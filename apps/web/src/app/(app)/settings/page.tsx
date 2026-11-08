import type { Metadata } from "next";

import { PageHeader } from "@/components/ledger/page-header";
import { EmailSettingsForm } from "@/components/settings/email-settings-form";

export const metadata: Metadata = { title: "Settings" };

export default function SettingsPage() {
  return (
    <>
      <PageHeader
        eyebrow="Admin"
        title="Settings"
        description="Who gets an email when an invoice needs attention, what it says, and who may email documents in. n8n sends the emails; these settings apply to the whole team."
      />
      <EmailSettingsForm />
    </>
  );
}
