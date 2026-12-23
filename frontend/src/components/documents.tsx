"use client";

import { type DocumentsState, STATUS } from "@/lib/use-documents";
import { ConfirmButton } from "./confirm-button";
import { UploadButton } from "./upload-button";

type Props = {
  store: DocumentsState;
  onFiles: (files: File[]) => void;
  onRemove: (id: string) => Promise<void>;
};

export function Documents({ store, onFiles, onRemove }: Props) {
  const { documents, loadError, uploading, rejected, refresh } = store;
  return (
    <div className="flex-1 overflow-y-auto px-4">
      <div className="mx-auto max-w-2xl animate-rise py-10">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <h1 className="text-2xl font-semibold">Documentos</h1>
          <UploadButton
            label="Subir documentos"
            disabled={Boolean(uploading)}
            onFiles={onFiles}
            className="button"
          >
            {uploading ? "Subiendo…" : "Subir documentos"}
          </UploadButton>
        </div>
        <p className="mt-3 text-sm text-faded">
          PDF, TXT, PNG, JPG o WEBP de hasta 20 MB. Los ven todas las personas de la empresa.
        </p>

        <div aria-live="polite" className="text-sm">
          {uploading && <p className="mt-3 truncate">Subiendo {uploading}</p>}
          {rejected.map(({ name, reason }, index) => (
            <p key={index} className="mt-3 break-words text-fault">
              {name}: {reason}
            </p>
          ))}
        </div>
        {loadError && (
          <p role="alert" className="mt-4 text-fault">
            {loadError}{" "}
            <button type="button" onClick={refresh} className="link">
              Reintentar
            </button>
          </p>
        )}
        {documents?.length === 0 && (
          <p className="mt-10 text-faded">
            Todavía no hay documentos. Subí el primero para empezar a preguntar.
          </p>
        )}

        <ul className="mt-6">
          {documents?.map(({ id, filename, status, error_message, can_delete }) => (
            <li key={id} className="flex items-center gap-4 border-b border-edge py-3">
              <div className="min-w-0 flex-1">
                <p className="truncate" title={filename}>
                  {filename}
                </p>
                <p className={`text-sm ${status === "failed" ? "text-fault" : "text-faded"}`}>
                  {STATUS[status]}
                  {error_message && `. ${error_message}`}
                </p>
              </div>
              {can_delete && (
                <ConfirmButton action="Borrar" subject={filename} onConfirm={() => onRemove(id)} />
              )}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
