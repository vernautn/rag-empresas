"use client";

import { useState } from "react";
import { downloadFile, errorMessage, type GeneratedFile } from "@/lib/api";
import { Icon } from "./icons";

export function FileCard({ file }: { file: GeneratedFile }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  async function download() {
    setBusy(true);
    setError(undefined);
    try {
      await downloadFile(file);
    } catch (cause) {
      setError(errorMessage(cause));
    }
    setBusy(false);
  }

  return (
    <>
      <button
        type="button"
        disabled={busy}
        onClick={download}
        className="flex w-full max-w-md items-center gap-3 rounded-xl border border-edge bg-sheet px-4 py-3 text-left transition-colors hover:border-faded disabled:opacity-60"
      >
        <Icon name="file" />
        <span className="min-w-0 flex-1 truncate font-medium" title={file.name}>
          {file.name}
        </span>
        <span className="shrink-0 text-sm font-medium text-pen">
          {busy ? "Descargando…" : "Descargar"}
        </span>
      </button>
      {error && (
        <p role="alert" className="mt-2 text-sm text-fault">
          {error}
        </p>
      )}
    </>
  );
}
