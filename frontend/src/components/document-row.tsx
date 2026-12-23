"use client";

import { type FormEvent, useState } from "react";
import { type CompanyDocument, errorMessage, type Folder } from "@/lib/api";
import { STATUS } from "@/lib/use-documents";
import { ConfirmButton } from "./confirm-button";
import { Icon } from "./icons";

const STATUS_STYLE = {
  pending: "bg-wait-soft text-wait",
  processing: "bg-wait-soft text-wait",
  ready: "bg-soft text-pen-dark",
  failed: "bg-fault-soft text-fault",
};

type Props = {
  document: CompanyDocument;
  folders: Folder[];
  /** En la lista de todos, dice en qué carpeta está. */
  showFolder: boolean;
  onMove: (folderId: string | null) => Promise<void>;
  onRemove: () => Promise<void>;
};

export function DocumentRow({ document, folders, showFolder, onMove, onRemove }: Props) {
  const { filename, status, error_message, can_delete, folder_id } = document;
  const [moving, setMoving] = useState(false);
  const folder = folders.find(({ id }) => id === folder_id);

  return (
    <li className="py-4">
      <div className="flex items-center gap-4">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-4 gap-y-2">
          <div className="min-w-0 flex-1 basis-52">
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
          <span className={`rounded-full px-3 py-1 text-sm font-semibold ${STATUS_STYLE[status]}`}>
            {STATUS[status]}
          </span>
        </div>
        {can_delete && (
          <div className="flex shrink-0 flex-wrap justify-end">
            {folders.length > 0 && (
              <button
                type="button"
                aria-label={`Mover ${filename}`}
                aria-expanded={moving}
                onClick={() => setMoving(!moving)}
                className="rounded-full px-3 py-1.5 text-sm font-medium text-faded transition-colors hover:bg-soft hover:text-ink"
              >
                Mover
              </button>
            )}
            <ConfirmButton action="Borrar" subject={filename} onConfirm={onRemove} />
          </div>
        )}
      </div>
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
