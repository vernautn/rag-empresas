"use client";

import { type DragEvent, useCallback, useEffect, useRef, useState } from "react";
import {
  type CompanyDocument,
  errorMessage,
  listDocuments,
  uploadDocument,
} from "@/lib/api";

const ACCEPT = ".txt,.pdf,.png,.jpg,.jpeg,.webp";
const MAX_BYTES = 20 * 1024 * 1024;
const POLL_MS = 3000;

const STATUS = {
  pending: "En espera",
  processing: "Leyendo…",
  ready: "Listo",
  failed: "No se pudo leer",
};

export function Documents({ companyId }: { companyId: string }) {
  const [documents, setDocuments] = useState<CompanyDocument[]>();
  const [loadError, setLoadError] = useState<string>();
  const [uploading, setUploading] = useState<string>();
  const [rejected, setRejected] = useState<{ name: string; reason: string }[]>([]);
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const refresh = useCallback(
    () =>
      listDocuments(companyId).then(
        (found) => {
          setLoadError(undefined);
          setDocuments(found);
        },
        (cause) => setLoadError(errorMessage(cause)),
      ),
    [companyId],
  );

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Mientras haya algo sin terminar, consulta el estado cada pocos segundos.
  const waiting = documents?.some(({ status }) => status === "pending" || status === "processing");
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(refresh, POLL_MS);
    return () => clearInterval(timer);
  }, [waiting, refresh]);

  async function upload(files: File[]) {
    if (uploading || files.length === 0) return;
    setRejected([]);
    for (const file of files) {
      setUploading(file.name);
      try {
        if (file.size > MAX_BYTES) {
          setRejected((all) => [...all, { name: file.name, reason: "Supera el máximo de 20 MB" }]);
          continue;
        }
        const document = await uploadDocument(companyId, file);
        setDocuments((all) => [document, ...(all ?? [])]);
      } catch (cause) {
        setRejected((all) => [...all, { name: file.name, reason: errorMessage(cause) }]);
      }
    }
    setUploading(undefined);
  }

  function drop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    void upload([...event.dataTransfer.files]);
  }

  return (
    <div
      onDragOver={(event) => {
        event.preventDefault();
        setDragging(true);
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);
      }}
      onDrop={drop}
      className={`flex min-h-0 flex-1 flex-col ${dragging ? "bg-sheet" : ""}`}
    >
      <div className="px-5 pt-5 pb-4">
        <h2 className="headline text-xl">Documentos</h2>
        <input
          ref={input}
          type="file"
          multiple
          accept={ACCEPT}
          aria-label="Elegir documentos"
          className="hidden"
          onChange={(event) => {
            void upload([...(event.target.files ?? [])]);
            event.target.value = ""; // Permite volver a elegir el mismo archivo.
          }}
        />
        <button
          type="button"
          disabled={Boolean(uploading)}
          onClick={() => input.current?.click()}
          className="button mt-4 w-full"
        >
          {uploading ? "Subiendo…" : "Subir documentos"}
        </button>
        <p className="mt-2 text-sm text-faded">
          {dragging
            ? "Soltalos acá para subirlos."
            : "También podés arrastrarlos. PDF, TXT, PNG, JPG o WEBP de hasta 20 MB."}
        </p>
        <div aria-live="polite" className="text-sm">
          {uploading && <p className="mt-3 truncate">Subiendo {uploading}</p>}
          {rejected.map(({ name, reason }, index) => (
            <p key={index} className="mt-3 break-words text-fault">
              <strong className="font-semibold">{name}</strong>: {reason}
            </p>
          ))}
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto border-t border-edge">
        {loadError && (
          <p role="alert" className="px-5 py-4 text-sm text-fault">
            {loadError}{" "}
            <button type="button" onClick={refresh} className="text-pen underline">
              Reintentar
            </button>
          </p>
        )}
        {documents?.length === 0 && (
          <p className="px-5 py-4 text-sm text-faded">
            Todavía no hay documentos. Subí el primero para empezar a preguntar.
          </p>
        )}
        <ul>
          {documents?.map(({ id, filename, status, error_message }) => (
            <li key={id} className="border-b border-edge px-5 py-3">
              <p className="truncate font-medium" title={filename}>
                {filename}
              </p>
              <p className={`text-sm ${status === "failed" ? "text-fault" : "text-faded"}`}>
                {STATUS[status]}
                {error_message && `. ${error_message}`}
              </p>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
