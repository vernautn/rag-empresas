"use client";

import { useEffect, useRef } from "react";
import type { Source } from "@/lib/api";

export function SourcePanel({ source, onClose }: { source: Source; onClose: () => void }) {
  const closeButton = useRef<HTMLButtonElement>(null);

  // Lleva el foco al panel y, al cerrarlo, lo devuelve a la cita que lo abrió.
  useEffect(() => {
    const opener = document.activeElement;
    closeButton.current?.focus();
    return () => {
      if (opener instanceof HTMLElement) opener.focus();
    };
  }, [source]);

  return (
    <section
      aria-label="Fuente citada"
      onKeyDown={(event) => event.key === "Escape" && onClose()}
      className="fixed inset-0 z-10 flex flex-col bg-sheet lg:static lg:w-[26rem] lg:shrink-0 lg:border-l lg:border-edge"
    >
      <div className="flex items-start gap-4 border-b border-edge px-6 py-4">
        <div className="min-w-0">
          <h2 className="font-semibold break-words">{source.filename}</h2>
          {source.page_number !== null && (
            <p className="text-sm text-faded">Página {source.page_number}</p>
          )}
        </div>
        <button
          ref={closeButton}
          type="button"
          onClick={onClose}
          className="ml-auto shrink-0 text-pen underline underline-offset-4"
        >
          Cerrar
        </button>
      </div>
      <div className="flex-1 overflow-y-auto px-6 py-6">
        {/* Un párrafo por bloque: si no, el resaltador también pinta las líneas vacías. */}
        {source.content.split(/\n{2,}/).map((paragraph, index) => (
          <p key={index} className="mb-4 leading-8 break-words whitespace-pre-line">
            <mark className="marked">{paragraph}</mark>
          </p>
        ))}
      </div>
    </section>
  );
}
