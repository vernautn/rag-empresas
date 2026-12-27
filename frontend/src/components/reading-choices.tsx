"use client";

import { type FormEvent, useState } from "react";
import type { LongReading, Offer, ReadingChoice } from "@/lib/api";

type OfferProps = {
  offer: Offer;
  busy: boolean;
  onRead: (reading: ReadingChoice[]) => void;
};

/** Los documentos que pueden ser, cuando se pidió resumir o comparar sin decir cuáles. */
export function OfferedDocuments({ offer: { task, documents }, busy, onRead }: OfferProps) {
  const [chosen, setChosen] = useState<string[]>([]);
  const comparing = task === "comparison";

  function choose(id: string) {
    if (!comparing) return onRead([{ document_id: id }]);
    setChosen((all) => (all.includes(id) ? all.filter((other) => other !== id) : [...all, id]));
  }

  return (
    <div className="mt-4 animate-rise">
      <ul
        aria-label={comparing ? "Documentos para comparar" : "Documentos para resumir"}
        className="flex flex-wrap gap-2 text-sm"
      >
        {documents.map(({ document_id: id, filename }) => (
          <li key={id} className="max-w-full">
            <button
              type="button"
              aria-pressed={comparing ? chosen.includes(id) : undefined}
              disabled={busy || (comparing && chosen.length === 2 && !chosen.includes(id))}
              onClick={() => choose(id)}
              className="max-w-full truncate rounded-full bg-page px-3.5 py-1.5 font-medium transition-colors enabled:hover:bg-marker disabled:opacity-50 aria-pressed:bg-marker"
            >
              {filename}
            </button>
          </li>
        ))}
      </ul>
      {comparing && (
        <button
          type="button"
          disabled={busy || chosen.length !== 2}
          onClick={() => onRead(chosen.map((document_id) => ({ document_id })))}
          className="button-quiet mt-3 text-sm"
        >
          Comparar
        </button>
      )}
    </div>
  );
}

type RangeProps = {
  reading: LongReading;
  busy: boolean;
  onRead: (reading: ReadingChoice[]) => void;
};

/** Para uno demasiado largo: qué páginas leer. */
export function PageRanges({ reading: { readable, documents }, busy, onRead }: RangeProps) {
  if (!documents.some(({ pages }) => pages)) return null;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    onRead(
      documents.map(({ document_id, pages }) => ({
        document_id,
        ...(pages && {
          first_page: Number(data.get(`first-${document_id}`)),
          last_page: Number(data.get(`last-${document_id}`)),
        }),
      })),
    );
  }

  return (
    <form onSubmit={submit} className="mt-3 space-y-3">
      {documents.map(({ document_id: id, filename, pages }) => {
        if (!pages) return null;
        const field = (name: string, label: string, value: number) => (
          <label className="flex items-center gap-2">
            {label}
            <input
              type="number"
              name={`${name}-${id}`}
              required
              min={1}
              max={pages}
              defaultValue={value}
              className="field w-24 py-1.5"
            />
          </label>
        );
        return (
          <fieldset key={id}>
            <legend className="mb-1.5 font-semibold break-words">{filename}</legend>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              {field("first", "De la página", 1)}
              {field("last", "a la", Math.min(pages, Math.max(1, Math.floor(readable / documents.length))))}
            </div>
          </fieldset>
        );
      })}
      <button type="submit" disabled={busy} className="button-quiet text-sm">
        {documents.length === 1 ? "Resumir esas páginas" : "Comparar esas páginas"}
      </button>
    </form>
  );
}
