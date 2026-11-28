"use client";

import { useState } from "react";
import { Copy, Loader2, RefreshCw, Sparkles } from "lucide-react";
import { toast } from "sonner";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { draftVendorEmail } from "@/lib/api";

/** "Draft email to vendor": the AI words an email from the problems found; the
 * reviewer edits and copies it. Nothing is sent from here. */
export function VendorEmailDialog({ caseId, vendorName }: { caseId: number; vendorName: string | null }) {
  const [open, setOpen] = useState(false);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [writing, setWriting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function write() {
    setWriting(true);
    setError(null);
    try {
      const draft = await draftVendorEmail(caseId);
      setSubject(draft.subject);
      setBody(draft.body);
    } catch (draftError) {
      setError(draftError instanceof Error ? draftError.message : "Couldn't write the email.");
    } finally {
      setWriting(false);
    }
  }

  function handleOpenChange(next: boolean) {
    setOpen(next);
    if (next && !body && !writing) write();
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(`Subject: ${subject}\n\n${body}`);
      toast.success("Email copied. Paste it into your email app.");
    } catch {
      toast.error("Couldn't copy. Select the text and copy it yourself.");
    }
  }

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogTrigger asChild>
        <Button variant="outline" size="sm" className="self-start">
          <Sparkles />
          Draft email to vendor
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Email to {vendorName ?? "the vendor"}</DialogTitle>
          <DialogDescription>
            Written by AI from the problems found. Every number is checked against the
            invoice. Read it and edit it before you send it.
          </DialogDescription>
        </DialogHeader>

        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}
        {writing ? (
          <div className="flex flex-col gap-3" aria-label="Writing the email">
            <Skeleton className="h-9 w-2/3" />
            <Skeleton className="h-56 w-full" />
          </div>
        ) : (
          body && (
            <div className="flex flex-col gap-3">
              <Input
                aria-label="Subject"
                value={subject}
                onChange={(event) => setSubject(event.target.value)}
              />
              <Textarea
                aria-label="Email text"
                value={body}
                onChange={(event) => setBody(event.target.value)}
                className="min-h-64 font-sans leading-relaxed"
              />
            </div>
          )
        )}

        <DialogFooter>
          <Button variant="outline" onClick={write} disabled={writing}>
            {writing ? <Loader2 className="animate-spin" /> : <RefreshCw />}
            {writing ? "Writing…" : "Write again"}
          </Button>
          <Button onClick={copy} disabled={writing || !body}>
            <Copy />
            Copy email
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
