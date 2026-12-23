"use client";

import { type DocumentsState, STATUS } from "@/lib/use-documents";
import { ConfirmButton } from "./confirm-button";
import { Icon } from "./icons";
import { UploadButton } from "./upload-button";

const STATUS_STYLE = {
  pending: "bg-wait-soft text-wait",
  processing: "bg-wait-soft text-wait",
  ready: "bg-soft text-pen-dark",
  failed: "bg-fault-soft text-fault",
};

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
          <h1 className="text-4xl font-bold">Documentos</h1>
          <UploadButton
            label="Subir documentos"
            disabled={Boolean(uploading)}
            onFiles={onFiles}
            className="button"
          >
            {uploading ? "Subiendo…" : "Subir documentos"}
          </UploadButton>
        </div>
        <p className="mt-3 text-faded">
          PDF, Word, Excel, PowerPoint, CSV, TXT o imágenes de hasta 20 MB. Los ven todas las personas de la empresa.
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
          <div className="card mt-8 border border-dashed border-edge px-6 py-12 text-center">
            <span className="mx-auto grid size-12 place-items-center rounded-full bg-soft text-pen">
              <Icon name="file" />
            </span>
            <h2 className="mt-4 text-lg font-bold">Todavía no hay documentos</h2>
            <p className="mt-1 text-faded">Subí el primero para empezar a preguntar.</p>
          </div>
        )}

        <ul className="card mt-8 divide-y divide-edge px-5 empty:hidden">
          {documents?.map(({ id, filename, status, error_message, can_delete }) => (
            <li key={id} className="flex items-center gap-4 py-4">
              <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-4 gap-y-2">
                <div className="min-w-0 flex-1 basis-52">
                  <p className="truncate font-semibold" title={filename}>
                    {filename}
                  </p>
                  {error_message && <p className="mt-0.5 text-sm text-fault">{error_message}</p>}
                </div>
                <span
                  className={`rounded-full px-3 py-1 text-sm font-semibold ${STATUS_STYLE[status]}`}
                >
                  {STATUS[status]}
                </span>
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
