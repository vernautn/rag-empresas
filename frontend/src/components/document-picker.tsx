"use client";

import { useState } from "react";
import type { CompanyDocument, Folder } from "@/lib/api";

/** Con menos documentos que esto, buscar por nombre no hace falta. */
const SEARCH_FROM = 8;

type Props = {
  documents: CompanyDocument[];
  folders: Folder[];
  selected: string[];
  onChange: (ids: string[]) => void;
  onClose: () => void;
};

const MARK = "size-4 shrink-0 accent-pen";
const ROW = "flex min-h-9 cursor-pointer items-center gap-3 rounded-lg px-2 hover:bg-page";

/** Elige sobre qué documentos se pregunta. Sin ninguno marcado, se usan todos. */
export function DocumentPicker({ documents, folders, selected, onChange, onClose }: Props) {
  const [search, setSearch] = useState("");
  const matching = documents.filter(({ filename }) =>
    filename.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()),
  );
  const groups = [
    ...folders.map(({ id, name }) => ({ id, name })),
    { id: null, name: "Sin carpeta" },
  ]
    .map((group) => ({
      ...group,
      documents: matching.filter(({ folder_id }) => folder_id === group.id),
    }))
    .filter((group) => group.documents.length > 0);

  const toggle = (ids: string[], checked: boolean) =>
    onChange(
      checked
        ? [...new Set([...selected, ...ids])]
        : selected.filter((id) => !ids.includes(id)),
    );

  return (
    <div
      role="group"
      aria-label="Documentos para responder"
      onKeyDown={(event) => {
        if (event.key === "Escape") onClose();
        // Enter en el buscador no tiene que mandar la pregunta.
        if (event.key === "Enter" && event.target instanceof HTMLInputElement) {
          event.preventDefault();
        }
      }}
      className="mb-3 animate-rise border-b border-edge pb-3 text-[0.9375rem]"
    >
      <p className="px-2 font-semibold">Responder solo con</p>
      {documents.length >= SEARCH_FROM && (
        <input
          type="search"
          autoFocus
          aria-label="Buscar documento"
          placeholder="Buscar por nombre"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          className="field mt-2 py-2"
        />
      )}
      <div className="mt-1 max-h-56 overflow-y-auto">
        {groups.length === 0 && (
          <p className="px-2 py-2 text-faded">
            {documents.length === 0
              ? "Todavía no hay documentos listos."
              : "Ningún documento tiene ese nombre."}
          </p>
        )}
        {groups.map(({ id, name, documents: inside }) => {
          const ids = inside.map((document) => document.id);
          const chosen = ids.filter((other) => selected.includes(other)).length;
          return (
            <div key={id ?? "none"}>
              {folders.length > 0 && (
                <label className={`${ROW} mt-1 font-semibold`}>
                  <input
                    type="checkbox"
                    checked={chosen === ids.length}
                    ref={(input) => {
                      if (input) input.indeterminate = chosen > 0 && chosen < ids.length;
                    }}
                    onChange={(event) => toggle(ids, event.target.checked)}
                    className={MARK}
                  />
                  <span className="truncate">{name}</span>
                </label>
              )}
              {inside.map((document) => (
                <label
                  key={document.id}
                  className={`${ROW} ${folders.length > 0 ? "pl-8" : ""}`}
                >
                  <input
                    type="checkbox"
                    checked={selected.includes(document.id)}
                    onChange={(event) => toggle([document.id], event.target.checked)}
                    className={MARK}
                  />
                  <span className="truncate" title={document.filename}>
                    {document.filename}
                  </span>
                </label>
              ))}
            </div>
          );
        })}
      </div>
      <div className="mt-2 flex items-center gap-4 px-2">
        <button type="button" onClick={onClose} className="button-quiet">
          Listo
        </button>
        {selected.length > 0 && (
          <button type="button" onClick={() => onChange([])} className="link">
            Usar todos
          </button>
        )}
      </div>
    </div>
  );
}
