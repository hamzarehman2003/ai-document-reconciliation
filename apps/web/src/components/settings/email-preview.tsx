"use client";

import { Mail } from "lucide-react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import type { EmailPreview as Preview } from "@/lib/api";

type Props = {
  preview: Preview | null;
  error: string | null;
  recipients: string[];
  replyTo: string | null;
};

/** The alert email as the admin will get it, for a real invoice. */
export function EmailPreview({ preview, error, recipients, replyTo }: Props) {
  return (
    <section className="rounded-lg border bg-card shadow-paper">
      <div className="flex items-center gap-2 border-b px-4 py-2.5">
        <Mail className="size-3.5 text-muted-foreground" strokeWidth={1.75} />
        <h2 className="eyebrow">Preview</h2>
        {preview && (
          <span className="ml-auto truncate text-xs text-muted-foreground">
            Invoice <span className="numeric">{preview.sample}</span>
          </span>
        )}
      </div>

      {error ? (
        <Alert variant="destructive" className="m-4 w-auto">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      ) : preview === null ? (
        <div className="flex flex-col gap-2 p-4">
          <Skeleton className="h-4 w-2/3" />
          <Skeleton className="h-40" />
        </div>
      ) : (
        <div className="flex flex-col">
          <dl className="grid grid-cols-[4.5rem_1fr] gap-x-2 gap-y-1 border-b px-4 py-3 text-sm">
            <dt className="text-muted-foreground">From</dt>
            <dd>InvoiceIQ</dd>
            <dt className="text-muted-foreground">To</dt>
            <dd className="numeric truncate text-[0.8125rem]">
              {recipients.length > 0 ? (
                recipients.join(", ")
              ) : (
                <span className="font-sans text-warning">Nobody yet: add a recipient</span>
              )}
            </dd>
            {replyTo && (
              <>
                <dt className="text-muted-foreground">Reply to</dt>
                <dd className="numeric truncate text-[0.8125rem]">{replyTo}</dd>
              </>
            )}
            <dt className="text-muted-foreground">Subject</dt>
            <dd className="font-medium">{preview.subject}</dd>
          </dl>
          <p className="px-4 py-4 text-sm leading-relaxed break-words whitespace-pre-wrap">
            {preview.text}
          </p>
        </div>
      )}
    </section>
  );
}
