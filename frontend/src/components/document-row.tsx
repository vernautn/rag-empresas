"use client";

import { type FormEvent, useState } from "react";
import { type CompanyDocument, type DocumentDate, errorMessage, type Folder } from "@/lib/api";
import { STATUS } from "@/lib/use-documents";
import { ConfirmButton } from "./confirm-button";
import { DocumentDates } from "./document-dates";
import { Icon } from "./icons";
import { UploadButton } from "./upload-button";

const STATUS_STYLE = {
  pending: "bg-wait-soft text-wait",
  processing: "bg-wait-soft text-wait",
  ready: "bg-soft text-pen-dark",
  failed: "bg-fault-soft text-fault",
};

type Props = {
  document: CompanyDocument;
  dates: DocumentDate[];
  folders: Folder[];
  /** En la lista de todos, dice en qué carpeta está. */
  showFolder: boolean;
  uploading: boolean;
  onMove: (folderId: string | null) => Promise<void>;
  onReplace: (file: File) => Promise<void>;
  /** Saca el aviso de que no se pudo reemplazar. */
  onDismiss: () => Promise<void>;
  onRemove: () => Promise<void>;
  onOpenDates: () => void;
  onFindDates: () => Promise<void>;
};

const ACTION =
  "rounded-full px-3 py-1.5 text-sm font-medium text-faded transition-colors enabled:hover:bg-soft enabled:hover:text-ink disabled:opacity-50";

export function DocumentRow(props: Props) {
  const { document, folders, showFolder, uploading, onMove, onReplace, onDismiss, onRemove } =
    props;
  const { filename, status, error_message, can_delete, folder_id, replacement } = document;
  const [moving, setMoving] = useState(false);
  const [error, setError] = useState<string>();
  const replacing = Boolean(replacement && replacement.status !== "failed");
  const folder = folders.find(({ id }) => id === folder_id);

  const attempt = (action: () => Promise<void>) => {
    setError(undefined);
    action().catch((cause) => setError(errorMessage(cause)));
  };

  return (
    <li className="py-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <div className="flex min-w-0 flex-1 basis-60 items-center gap-4">
          <div className="min-w-0 flex-1">
            <p className="truncate font-semibold" title={filename}>
              {filename}
            </p>
            {showFolder && folder && (
              <p className="mt-0.5 flex items-center gap-1.5 text-sm text-faded">
                <Icon name={folder.restricted ? "lock" : "folder"} size={15} />
                <span className="truncate">{folder.name}</span>
              </p>
            )}
            {error_message && <p className="mt-0.5 text-sm text-fault">{error_message}</p>}
          </div>
          <span
            className={`shrink-0 rounded-full px-3 py-1 text-sm font-semibold ${STATUS_STYLE[replacing ? "processing" : status]}`}
          >
            {replacing ? "Reemplazando…" : STATUS[status]}
          </span>
        </div>
        {can_delete && (
          <div className="ml-auto flex shrink-0 flex-wrap justify-end">
            <UploadButton
              label={`Reemplazar ${filename}`}
              single={`Elegir la versión nueva de ${filename}`}
              disabled={uploading || replacing}
              onFiles={([file]) => file && attempt(() => onReplace(file))}
              className={ACTION}
            >
              Reemplazar
            </UploadButton>
            {folders.length > 0 && (
              <button
                type="button"
                aria-label={`Mover ${filename}`}
                aria-expanded={moving}
                onClick={() => setMoving(!moving)}
                className={ACTION}
              >
                Mover
              </button>
            )}
            <ConfirmButton action="Borrar" subject={filename} onConfirm={onRemove} />
          </div>
        )}
      </div>
      <div aria-live="polite" className="text-sm break-words">
        {replacement && replacing && (
          <p className="mt-1 text-faded">
            Leyendo {replacement.filename}. Hasta que termine, sigue la versión anterior.
          </p>
        )}
        {replacement?.status === "failed" && (
          <p className="mt-2 rounded-control bg-fault-soft px-3 py-2 text-fault">
            {replacementError(document)}{" "}
            {can_delete && (
              <button type="button" onClick={() => attempt(onDismiss)} className="link">
                Entendido
              </button>
            )}
          </p>
        )}
        {error && <p className="mt-1 text-fault">{error}</p>}
      </div>
      <DocumentDates
        document={document}
        dates={props.dates}
        onOpen={props.onOpenDates}
        onSearch={() => attempt(props.onFindDates)}
      />
      {moving && (
        <MoveForm
          current={folder_id}
          folders={folders}
          onMove={onMove}
          onClose={() => setMoving(false)}
        />
      )}
    </li>
  );
}

/** El motivo ya termina en punto, salvo los más cortos. */
export function replacementError({ replacement, status }: CompanyDocument): string {
  const reason = replacement?.error_message?.replace(/\.$/, "") ?? "Algo falló";
  // Si el anterior tampoco se había podido leer, no hay nada que siga valiendo.
  return `No se pudo reemplazar: ${reason}.${status === "failed" ? "" : " Sigue la versión anterior."}`;
}

type MoveProps = {
  current: string | null;
  folders: Folder[];
  onMove: (folderId: string | null) => Promise<void>;
  onClose: () => void;
};

function MoveForm({ current, folders, onMove, onClose }: MoveProps) {
  const [target, setTarget] = useState(current ?? "");
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const folder = folders.find(({ id }) => id === target);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      await onMove(target || null);
      onClose();
    } catch (cause) {
      setError(errorMessage(cause));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="mt-3 animate-rise rounded-control bg-page p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <select
          autoFocus
          aria-label="Carpeta"
          value={target}
          onChange={(event) => setTarget(event.target.value)}
          className="field min-w-0 flex-1 basis-40 py-2"
        >
          <option value="">Sin carpeta</option>
          {folders.map(({ id, name }) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </select>
        <button type="submit" disabled={busy || target === (current ?? "")} className="button">
          Mover
        </button>
        <button type="button" onClick={onClose} className="button-quiet">
          Cancelar
        </button>
      </div>
      <p aria-live="polite" className="mt-2 text-faded">
        {folder?.restricted
          ? "Lo van a ver solo quienes tienen acceso a esa carpeta."
          : "Lo va a ver toda la empresa."}
      </p>
      {error && (
        <p role="alert" className="mt-2 text-fault">
          {error}
        </p>
      )}
    </form>
  );
}
