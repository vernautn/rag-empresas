"use client";

import { useEffect, useState } from "react";
import { getReadingsLeft } from "@/lib/api";

type Props = {
  companyId: string;
  /** Los documentos elegidos: uno para resumir, dos para comparar. */
  count: 1 | 2;
  busy: boolean;
  onRead: () => void;
};

/** Con uno o dos documentos elegidos, leerlos enteros en vez de preguntar. */
export function ReadingActions({ companyId, count, busy, onRead }: Props) {
  const [limit, setLimit] = useState<{ left: number; quota: number }>();
  // Al terminar de leer uno, queda menos. Si no se puede saber, el botón sirve igual.
  useEffect(() => {
    if (busy) return;
    let current = true;
    getReadingsLeft(companyId).then(
      (next) => current && setLimit(next),
      () => {},
    );
    return () => {
      current = false;
    };
  }, [companyId, busy]);

  const enough = !limit || limit.left >= count;
  return (
    <div className="mb-2 flex animate-rise flex-wrap items-center gap-x-3 gap-y-1 text-sm">
      <button
        type="button"
        disabled={busy || !enough}
        onClick={onRead}
        className="button-quiet min-h-9 px-4 py-1.5"
      >
        {count === 1 ? "Resumir" : "Comparar"}
      </button>
      <span className="text-faded">
        {count === 1 ? "Lee el documento entero." : "Lee los dos enteros."}
        {limit && ` Quedan ${limit.left} de ${limit.quota} lecturas este mes.`}
      </span>
    </div>
  );
}
