"use client";

import { useCallback, useEffect, useState } from "react";
import { errorMessage, getUsage, type Usage as UsageData } from "@/lib/api";

const NAMES = {
  questions: "Preguntas",
  files: "Archivos armados",
  readings: "Documentos leídos enteros",
  documents: "Documentos subidos",
};

export function Usage({ companyId }: { companyId: string }) {
  const [usage, setUsage] = useState<UsageData>();
  const [error, setError] = useState<string>();

  const load = useCallback(
    () =>
      getUsage(companyId).then(
        (found) => {
          setError(undefined);
          setUsage(found);
        },
        (cause) => setError(errorMessage(cause)),
      ),
    [companyId],
  );
  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="flex-1 overflow-y-auto px-4">
      <div className="mx-auto max-w-2xl animate-rise py-10">
        <h1 className="text-4xl font-bold">Uso del mes</h1>
        {error && (
          <p role="alert" className="mt-4 text-fault">
            {error}{" "}
            <button type="button" onClick={load} className="link">
              Reintentar
            </button>
          </p>
        )}
        {usage && (
          <>
            <p className="mt-3 text-faded">
              Plan {usage.plan}. Se renueva el {longDate(usage.renews_on)}.
            </p>
            <ul className="card mt-8 divide-y divide-edge px-5 sm:px-6">
              {usage.limits.map(({ kind, used, quota }) => {
                const share = quota === 0 ? 1 : Math.min(used / quota, 1);
                const color = share === 1 ? "bg-fault" : share >= 0.8 ? "bg-wait" : "bg-pen";
                return (
                  <li key={kind} className="py-5">
                    <div className="flex items-baseline justify-between gap-4">
                      <span className="font-semibold">{NAMES[kind]}</span>
                      <span className="text-faded tabular-nums">
                        <strong className="text-lg text-ink">{used.toLocaleString("es-AR")}</strong>{" "}
                        de {quota.toLocaleString("es-AR")}
                      </span>
                    </div>
                    <div aria-hidden="true" className="mt-3 h-2 overflow-hidden rounded-full bg-soft">
                      <div className={`h-full rounded-full ${color}`} style={{ width: `${share * 100}%` }} />
                    </div>
                    {share === 1 && (
                      <p className="mt-2 text-sm text-fault">
                        Se llegó al límite. Vuelve a estar disponible el {longDate(usage.renews_on)}.
                      </p>
                    )}
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </div>
    </div>
  );
}

/** La fecha viene sin hora: se lee como local, para que no se corra un día. */
const longDate = (date: string) =>
  new Date(`${date}T00:00`).toLocaleDateString("es-AR", { day: "numeric", month: "long" });
