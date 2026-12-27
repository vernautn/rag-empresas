"use client";

import { useEffect, useRef, useState } from "react";
import type { Decision, DuplicateQuestion } from "@/lib/use-documents";

/** Pregunta qué hacer con un archivo que se llama igual que un documento que ya está. */
export function DuplicateDialog({ question }: { question: DuplicateQuestion }) {
  const { duplicate, more, decide } = question;
  const dialog = useRef<HTMLDialogElement>(null);
  const [forAll, setForAll] = useState(false);

  useEffect(() => {
    dialog.current?.showModal();
  }, []);

  const choose = (decision: Decision) => () => decide(decision, forAll);

  return (
    <dialog
      ref={dialog}
      aria-labelledby="duplicate-title"
      onCancel={(event) => {
        event.preventDefault();
        choose("cancel")();
      }}
      className="card m-auto w-[min(30rem,calc(100vw-2rem))] animate-rise p-6 text-ink shadow-float backdrop:bg-ink/40"
    >
      <h2 id="duplicate-title" className="text-xl font-bold break-words">
        Ya hay un documento que se llama «{duplicate.filename}»
      </h2>
      {duplicate.folder_name && (
        <p className="mt-1 text-faded">Está en la carpeta {duplicate.folder_name}.</p>
      )}
      <p className="mt-3">
        {duplicate.can_replace
          ? "Si lo reemplazás, queda solo el nuevo y el chat deja de usar el anterior."
          : "No lo podés reemplazar: solo puede hacerlo quien lo subió o alguien que administre la empresa."}
      </p>
      {more && (
        <label className="mt-4 flex w-fit cursor-pointer items-center gap-2.5 font-medium">
          <input
            type="checkbox"
            checked={forAll}
            onChange={(event) => setForAll(event.target.checked)}
            className="size-5 accent-pen"
          />
          Hacer lo mismo con los demás
        </label>
      )}
      <div className="mt-6 flex flex-wrap gap-2">
        {duplicate.can_replace && (
          <button type="button" onClick={choose("replace")} className="button">
            Reemplazar
          </button>
        )}
        <button
          type="button"
          onClick={choose("keep")}
          className={duplicate.can_replace ? "button-quiet" : "button"}
        >
          Guardar los dos
        </button>
        <button type="button" onClick={choose("cancel")} className="button-quiet">
          Cancelar
        </button>
      </div>
    </dialog>
  );
}
