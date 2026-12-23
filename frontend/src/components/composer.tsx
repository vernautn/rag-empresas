"use client";

import { type FormEvent, type KeyboardEvent, useState } from "react";
import { type DocumentsState, STATUS } from "@/lib/use-documents";
import { Icon } from "./icons";
import { UploadButton } from "./upload-button";

type Props = {
  store: DocumentsState;
  /** Los que se subieron desde el chat, para mostrar cómo van. */
  attachedIds: string[];
  busy: boolean;
  onFiles: (files: File[]) => void;
  onAsk: (question: string) => void;
};

export function Composer({ store, attachedIds, busy, onFiles, onAsk }: Props) {
  const [draft, setDraft] = useState("");
  const attached = store.documents?.filter(({ id }) => attachedIds.includes(id)) ?? [];
  const canSend = Boolean(draft.trim()) && !busy;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!canSend) return;
    onAsk(draft.trim());
    setDraft("");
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
            {attached.map(({ id, filename, status, error_message }) => (
              <li key={id} className="max-w-full animate-rise rounded-control bg-page px-3 py-1.5 break-words">
                {filename}{" "}
                <span className={status === "failed" ? "text-fault" : "text-faded"}>
                  {STATUS[status]}
                  {error_message && `. ${error_message}`}
                </span>
              </li>
            ))}
          </ul>
        )}
        {store.rejected.map(({ name, reason }, index) => (
          <p key={index} className="mb-2 px-1 break-words text-fault">
            {name}: {reason}
          </p>
        ))}
      </div>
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
      <div className="mt-1 flex items-center justify-between">
        <UploadButton
          label="Subir documentos a la empresa"
          disabled={Boolean(store.uploading)}
          onFiles={onFiles}
          className="icon-button size-11 rounded-full bg-page disabled:opacity-50"
        >
          <Icon name="plus" />
        </UploadButton>
        <button
          type="submit"
          aria-label="Enviar pregunta"
          title="Enviar pregunta"
          disabled={!canSend}
          className="grid size-11 place-items-center rounded-full bg-pen text-white transition hover:bg-pen-dark active:scale-90 disabled:opacity-40"
        >
          <Icon name="send" />
        </button>
      </div>
    </form>
  );
}
