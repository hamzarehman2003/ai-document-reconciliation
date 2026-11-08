"use client";

import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

type Props = {
  placeholders: { name: string; description: string }[];
  onInsert: (token: string) => void;
};

/** Click a placeholder to put it where the cursor is in the last field you edited. */
export function PlaceholderList({ placeholders, onInsert }: Props) {
  return (
    <div className="flex flex-col gap-2">
      <p className="text-xs text-muted-foreground">
        Placeholders are filled in for each invoice. Click one to add it where your cursor is.
      </p>
      <div className="flex flex-wrap gap-1.5">
        {placeholders.map((placeholder) => (
          <Tooltip key={placeholder.name}>
            <TooltipTrigger asChild>
              <button
                type="button"
                // Keep the cursor in the text field: insert without taking the focus.
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => onInsert(`{${placeholder.name}}`)}
                className="numeric rounded-md border bg-muted/60 px-1.5 py-0.5 text-xs text-foreground/80 transition-colors hover:border-primary/40 hover:bg-accent"
              >
                {`{${placeholder.name}}`}
              </button>
            </TooltipTrigger>
            <TooltipContent>{placeholder.description}</TooltipContent>
          </Tooltip>
        ))}
      </div>
    </div>
  );
}
