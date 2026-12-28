"use client";

import { useState } from "react";
import type { DocumentDate } from "@/lib/api";
import type { DocumentsState } from "@/lib/use-documents";
import type { FoldersState } from "@/lib/use-folders";
import { DocumentRow } from "./document-row";
import { FolderForm } from "./folder-form";
import { Icon } from "./icons";
import { UploadButton } from "./upload-button";

type Props = {
  companyId: string;
  isAdmin: boolean;
  store: DocumentsState;
  foldersStore: FoldersState;
  /** Sin esto, se ven los documentos de todas las carpetas. */
  folderId?: string;
  dates: DocumentDate[];
  onOpenFolder: (id?: string) => void;
  /** Sin esto, es la demo: se miran, pero no se cambian. */
  onFiles?: (files: File[]) => void;
  onRemove: (id: string) => Promise<void>;
  onOpenDates: () => void;
};

const PILL =
  "flex min-h-10 max-w-full items-center gap-2 rounded-full px-4 font-semibold transition-colors";
const FILTER = `${PILL} bg-sheet text-faded hover:bg-soft hover:text-ink aria-pressed:bg-ink aria-pressed:text-white`;

export function Documents(props: Props) {
  const { companyId, isAdmin, store, foldersStore, folderId, onOpenFolder, onFiles, onRemove } =
    props;
  const { dates, onOpenDates } = props;
  const { documents, loadError, uploading, rejected, refresh, move } = store;
  const { folders } = foldersStore;
  const [editing, setEditing] = useState<"new" | "current">();

  const folder = folders.find(({ id }) => id === folderId);
  const listed = folder
    ? documents?.filter(({ folder_id }) => folder_id === folder.id)
    : documents;

  function open(id?: string) {
    setEditing(undefined);
    onOpenFolder(id);
  }

  return (
    <div className="flex-1 overflow-y-auto px-4">
      <div className="mx-auto max-w-2xl animate-rise py-10">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <h1 className="text-4xl font-bold">Documentos</h1>
          {onFiles && (
            <UploadButton
              label={folder ? `Subir documentos a ${folder.name}` : "Subir documentos"}
              disabled={Boolean(uploading)}
              onFiles={onFiles}
              className="button"
            >
              {uploading ? "Subiendo…" : "Subir documentos"}
            </UploadButton>
          )}
        </div>
        {onFiles ? (
          <p className="mt-3 text-faded">
            PDF, Word, Excel, PowerPoint, CSV, TXT o imágenes de hasta 20 MB.{" "}
            {folder ? (
              <>
                Lo que subas ahora va a {folder.name}:{" "}
                {folder.restricted
                  ? "lo ven quienes administran la empresa y las personas elegidas."
                  : "lo ve toda la empresa."}
              </>
            ) : (
              "Lo que subas acá lo ve toda la empresa."
            )}
          </p>
        ) : (
          <p className="mt-3 text-faded">
            Son inventados. En la demo podés preguntar sobre ellos, pero no subir otros ni cambiarlos.
          </p>
        )}

        {(folders.length > 0 || isAdmin) && (
          <div role="group" aria-label="Carpetas" className="mt-6 flex flex-wrap gap-2">
            {folders.length > 0 && (
              <button
                type="button"
                aria-pressed={!folder}
                onClick={() => open()}
                className={FILTER}
              >
                Todos
              </button>
            )}
            {folders.map(({ id, name, restricted }) => (
              <button
                key={id}
                type="button"
                aria-pressed={id === folder?.id}
                onClick={() => open(id)}
                className={FILTER}
              >
                <Icon name={restricted ? "lock" : "folder"} size={17} />
                <span className="truncate">{name}</span>
                {restricted && <span className="sr-only">(privada)</span>}
              </button>
            ))}
            {isAdmin && (
              <button
                type="button"
                aria-expanded={editing === "new"}
                onClick={() => setEditing("new")}
                className={`${PILL} text-pen hover:bg-soft`}
              >
                <Icon name="plus" size={17} />
                Nueva carpeta
              </button>
            )}
          </div>
        )}
        {foldersStore.error && (
          <p role="alert" className="mt-4 text-fault">
            {foldersStore.error}{" "}
            <button type="button" onClick={foldersStore.refresh} className="link">
              Reintentar
            </button>
          </p>
        )}
        {editing && (editing === "new" || folder) && (
          <FolderForm
            key={editing === "new" ? "new" : folder?.id}
            companyId={companyId}
            folder={editing === "current" ? folder : undefined}
            onSave={async (data) => {
              const saved = await foldersStore.save(
                data,
                editing === "current" ? folder?.id : undefined,
              );
              open(saved.id);
            }}
            onRemove={async () => {
              if (!folder) return;
              await foldersStore.remove(folder.id);
              open();
            }}
            onClose={() => setEditing(undefined)}
          />
        )}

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

        {folder && isAdmin && !editing && (
          <div className="mt-6 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-[0.9375rem]">
            <p className="min-w-0 text-faded">{whoSees(folder.restricted, folder.user_ids.length)}</p>
            <button type="button" onClick={() => setEditing("current")} className="link">
              Editar carpeta
            </button>
          </div>
        )}
        {listed?.length === 0 && (
          <div className="card mt-6 border border-dashed border-edge px-6 py-12 text-center">
            <span className="mx-auto grid size-12 place-items-center rounded-full bg-soft text-pen">
              <Icon name={folder ? "folder" : "file"} />
            </span>
            <h2 className="mt-4 text-lg font-bold">
              {folder ? "Esta carpeta está vacía" : "Todavía no hay documentos"}
            </h2>
            <p className="mt-1 text-faded">
              {folder
                ? "Subí documentos acá, o mové los que ya están en la empresa."
                : "Subí el primero para empezar a preguntar."}
            </p>
          </div>
        )}

        <ul className="card mt-6 divide-y divide-edge px-5 empty:hidden">
          {listed?.map((document) => (
            <DocumentRow
              key={document.id}
              document={document}
              folders={folders}
              showFolder={!folder}
              uploading={Boolean(uploading)}
              onMove={(target) => move(document.id, target)}
              onReplace={(file) => store.replace(document.id, file)}
              onDismiss={() => store.dismissReplacement(document.id)}
              onRemove={() => onRemove(document.id)}
              dates={dates.filter(({ document_id }) => document_id === document.id)}
              onOpenDates={onOpenDates}
              onFindDates={() => store.findDates(document.id)}
            />
          ))}
        </ul>
      </div>
    </div>
  );
}

function whoSees(restricted: boolean, chosen: number): string {
  if (!restricted) return "La ve toda la empresa.";
  if (chosen === 0) return "La ven solo quienes administran la empresa.";
  return `La ven quienes administran la empresa y ${chosen === 1 ? "una persona más" : `${chosen} personas más`}.`;
}
