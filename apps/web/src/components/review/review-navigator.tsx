"use client";

import { useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ChevronLeft, ChevronRight } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Kbd } from "@/components/ui/kbd";
import { listMatchCases, type MatchCase } from "@/lib/api";
import { useShortcuts } from "@/lib/use-shortcuts";

/** Invoices waiting for a decision, in the review queue's order: problems first,
 * then matched invoices ready to approve. */
function decisionQueue(cases: MatchCase[]): number[] {
  const pending = cases.filter((item) => item.review_status === "pending");
  return [
    ...pending.filter((item) => item.status === "needs_review"),
    ...pending.filter((item) => item.status === "matched"),
  ].map((item) => item.invoice_id);
}

/** "3 of 8 waiting for a decision", with previous / next (also K / J). */
export function ReviewNavigator({ invoiceId, refreshKey }: { invoiceId: number; refreshKey: string }) {
  const router = useRouter();
  const [queue, setQueue] = useState<number[] | null>(null);

  useEffect(() => {
    listMatchCases()
      .then((cases) => setQueue(decisionQueue(cases)))
      .catch(() => setQueue(null));
  }, [refreshKey]);

  const index = queue?.indexOf(invoiceId) ?? -1;
  const previous = queue && index > 0 ? queue[index - 1] : null;
  // Not in the queue (already decided): "next" is the first invoice still waiting.
  const next = queue ? (index >= 0 ? queue[index + 1] : queue.find((id) => id !== invoiceId)) : null;

  useShortcuts({
    j: () => next && router.push(`/review/${next}`),
    k: () => previous && router.push(`/review/${previous}`),
  });

  if (!queue || queue.length === 0) return null;
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
      <span className="text-muted-foreground">
        {index >= 0
          ? `${index + 1} of ${queue.length} waiting for a decision`
          : `${queue.length} invoice${queue.length === 1 ? "" : "s"} still waiting for a decision`}
      </span>
      <div className="flex gap-1.5">
        <NavButton href={previous} label="Previous" shortcut="K" icon={<ChevronLeft />} />
        <NavButton href={next ?? null} label="Next" shortcut="J" icon={<ChevronRight />} after />
      </div>
    </div>
  );
}

function NavButton({
  href,
  label,
  shortcut,
  icon,
  after = false,
}: {
  href: number | null;
  label: string;
  shortcut: string;
  icon: ReactNode;
  after?: boolean;
}) {
  const content = (
    <>
      {!after && icon}
      {label}
      <Kbd>{shortcut}</Kbd>
      {after && icon}
    </>
  );
  if (href === null) {
    return (
      <Button variant="outline" size="sm" disabled>
        {content}
      </Button>
    );
  }
  return (
    <Button variant="outline" size="sm" asChild>
      <Link href={`/review/${href}`}>{content}</Link>
    </Button>
  );
}
