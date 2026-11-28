"use client";

import { useState } from "react";

import { UploadForm } from "@/components/upload-form";
import { UploadProgress } from "@/components/upload-progress";
import type { UploadResponse, UploadResult } from "@/lib/api";

/** Upload on top, then each file moving through reading and the 3-way match. */
export function UploadWorkspace() {
  const [results, setResults] = useState<UploadResult[]>([]);
  const [uploads, setUploads] = useState(0);

  function handleUploaded(response: UploadResponse) {
    setResults(response.results);
    setUploads((count) => count + 1); // a new upload starts fresh progress
  }

  return (
    <div className="flex flex-col gap-6">
      <UploadForm onUploaded={handleUploaded} />
      {results.length > 0 && <UploadProgress key={uploads} results={results} />}
    </div>
  );
}
