"use client";

import { type FormEvent, type KeyboardEvent, useState } from "react";
import type { Folder, ReadingChoice } from "@/lib/api";
import { type DocumentsState, STATUS } from "@/lib/use-documents";
import { DocumentPicker } from "./document-picker";
import { replacementError } from "./document-row";
import { Icon } from "./icons";
import { ReadingActions } from "./reading-actions";
import { UploadButton } from "./upload-button";

type Props = {
  companyId: string;
  store: DocumentsState;
  folders: Folder[];
  /** Los documentos elegidos para responder. Vacío: todos. */
  scope: string[];
  /** Los que se subieron desde el chat, para mostrar cómo van. */
  attachedIds: string[];
  busy: boolean;
  onFiles?: (files: File[]) => void;
  onScope: (ids: string[]) => void;
  onAsk: (question: string) => void;
  onRead: (reading: ReadingChoice[]) => void;
};

export function Composer(props: Props) {
  const { companyId, store, folders, scope, attachedIds, busy } = props;
  const { onFiles, onScope, onAsk, onRead } = props;
  const [draft, setDraft] = useState("");
  const [picking, setPicking] = useState(false);
  const attached = [...new Set(attachedIds.flatMap((id) => store.find(id) ?? []))];
  const canSend = Boolean(draft.trim()) && !busy;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!canSend) return;
    onAsk(draft.trim());
    setDraft("");
    setPicking(false);
  }

  function submitOnEnter(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  }

  return (
    <form
      onSubmit={submit}
      className="card border border-edge p-3 shadow-float transition-colors [view-transition-name:composer] focus-within:border-pen"
    >
      <div aria-live="polite" className="text-sm">
        {(attached.length > 0 || store.uploading) && (
          <ul className="mb-2 flex flex-wrap gap-2">
            {store.uploading && (
              <li className="max-w-full animate-rise truncate rounded-control bg-page px-3 py-1.5">
                {store.uploading} <span className="text-faded">Subiendo…</span>
              </li>
            )}
            {attached.map((document) => {
              const { id, filename, status, error_message, replacement } = document;
              const failed = (replacement ?? document).status === "failed";
              return (
                <li key={id} className="max-w-full animate-rise rounded-control bg-page px-3 py-1.5 break-words">
                  {filename}{" "}
                  <span className={failed ? "text-fault" : "text-faded"}>
                    {!replacement && STATUS[status]}
                    {!replacement && error_message && `. ${error_message}`}
                    {replacement && (failed ? replacementError(document) : "Reemplazando…")}
                  </span>
                </li>
              );
            })}
          </ul>
        )}
        {store.rejected.map(({ name, reason }, index) => (
          <p key={index} className="mb-2 px-1 break-words text-fault">
            {name}: {reason}
          </p>
        ))}
      </div>
      {picking && (
        <DocumentPicker
          documents={store.documents?.filter(({ status }) => status === "ready") ?? []}
          folders={folders}
          selected={scope}
          onChange={onScope}
          onClose={() => setPicking(false)}
        />
      )}
      {(scope.length === 1 || scope.length === 2) && (
        <ReadingActions
          companyId={companyId}
          count={scope.length}
          busy={busy}
          onRead={() => {
            setPicking(false);
            onRead(scope.map((document_id) => ({ document_id })));
          }}
        />
      )}
      <textarea
        aria-label="Tu pregunta"
        placeholder="Preguntá algo sobre tus documentos"
        autoFocus
        rows={2}
        maxLength={2000}
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onKeyDown={submitOnEnter}
        className="field-sizing-content max-h-60 min-h-14 w-full resize-none bg-transparent px-1.5 py-1 outline-none placeholder:text-faded"
      />
      <div className="mt-1 flex items-center gap-2">
        {onFiles && (
          <UploadButton
            label="Subir documentos para toda la empresa"
            disabled={Boolean(store.uploading)}
            onFiles={onFiles}
            className="icon-button size-11 rounded-full bg-page disabled:opacity-50"
          >
            <Icon name="plus" />
          </UploadButton>
        )}
        <button
          type="button"
          aria-expanded={picking}
          title="Elegir con qué documentos responder"
          onClick={() => setPicking(!picking)}
          className={`flex min-h-11 min-w-0 items-center gap-2 rounded-full px-4 text-[0.9375rem] font-semibold transition-colors ${scope.length > 0 ? "bg-soft text-pen-dark hover:bg-marker" : "text-faded hover:bg-page hover:text-ink"}`}
        >
          <Icon name="file" size={18} />
          <span className="truncate">{scopeLabel(scope, store)}</span>
        </button>
        <button
          type="submit"
          aria-label="Enviar pregunta"
          title="Enviar pregunta"
          disabled={!canSend}
          className="ml-auto grid size-11 shrink-0 place-items-center rounded-full bg-pen text-white transition hover:bg-pen-dark active:scale-90 disabled:opacity-40"
        >
          <Icon name="send" />
        </button>
      </div>
    </form>
  );
}

function scopeLabel(scope: string[], { documents }: DocumentsState): string {
  if (scope.length === 0) return "Todos los documentos";
  if (scope.length > 1) return `Solo ${scope.length} documentos`;
  return `Solo ${documents?.find(({ id }) => id === scope[0])?.filename}`;
}
