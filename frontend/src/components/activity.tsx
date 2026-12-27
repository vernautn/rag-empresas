"use client";

import { type ReactNode, useCallback, useEffect, useId, useState } from "react";
import {
  type ActivityAction,
  type ActivityEntry,
  type ActivitySummary,
  errorMessage,
  getActivitySummary,
  listActivity,
} from "@/lib/api";

/** Lo que se puede elegir para ver, en el orden en que aparece. */
const ACTIONS: Record<ActivityAction, string> = {
  document_uploaded: "Documentos subidos",
  document_replaced: "Documentos reemplazados",
  document_moved: "Documentos movidos",
  document_deleted: "Documentos borrados",
  member_joined: "Personas que entraron",
  member_left: "Personas que salieron",
  member_removed: "Personas quitadas",
  admin_granted: "Administradores nombrados",
  admin_revoked: "Administradores que dejaron de serlo",
  company_created: "Creación de la empresa",
};

export function Activity({ companyId }: { companyId: string }) {
  const [summary, setSummary] = useState<ActivitySummary>();
  const [error, setError] = useState<string>();
  const [person, setPerson] = useState("");
  const [action, setAction] = useState("");

  const load = useCallback(
    () =>
      getActivitySummary(companyId).then(
        (found) => {
          setError(undefined);
          setSummary(found);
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
        <h1 className="text-4xl font-bold">Actividad</h1>
        {error && (
          <p role="alert" className="mt-4 text-fault">
            {error}{" "}
            <button type="button" onClick={load} className="link">
              Reintentar
            </button>
          </p>
        )}
        {summary && (
          <>
            <p className="mt-3 text-faded">
              Quién hizo qué en la empresa desde el {fullDate(summary.since)}. Nadie lo puede cambiar
              ni borrar desde la app.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Filter label="Persona" value={person} onChange={setPerson} all="Todas">
                {summary.people.map(({ user_id, email }) => (
                  <option key={user_id} value={user_id}>
                    {email}
                  </option>
                ))}
              </Filter>
              <Filter label="Qué pasó" value={action} onChange={setAction} all="Todo">
                {Object.entries(ACTIONS).map(([value, name]) => (
                  <option key={value} value={value}>
                    {name}
                  </option>
                ))}
              </Filter>
            </div>
            {/* Con otro filtro empieza de cero: no se mezcla con lo que esté llegando del anterior. */}
            <Entries
              key={`${person} ${action}`}
              companyId={companyId}
              person={person}
              action={action}
            />
          </>
        )}
      </div>
    </div>
  );
}

type FilterProps = {
  label: string;
  value: string;
  all: string;
  onChange: (value: string) => void;
  children: ReactNode;
};

function Filter({ label, value, all, onChange, children }: FilterProps) {
  const id = useId();
  return (
    <div className="min-w-0 flex-1 basis-52">
      <label htmlFor={id} className="text-sm font-semibold">
        {label}
      </label>
      <select
        id={id}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="field mt-1.5 truncate"
      >
        <option value="">{all}</option>
        {children}
      </select>
    </div>
  );
}

type EntriesProps = { companyId: string; person: string; action: string };

function Entries({ companyId, person, action }: EntriesProps) {
  const [entries, setEntries] = useState<ActivityEntry[]>([]);
  /** Desde dónde sigue. null: ya está todo. */
  const [next, setNext] = useState<number | null>();
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);

  const load = useCallback(
    (before?: number) =>
      listActivity(companyId, { person, action, before }).then(
        (page) => {
          setError(undefined);
          setEntries((all) => (before ? [...all, ...page.entries] : page.entries));
          setNext(page.next);
        },
        (cause) => setError(errorMessage(cause)),
      ),
    [companyId, person, action],
  );
  useEffect(() => {
    void load();
  }, [load]);

  async function loadMore() {
    setBusy(true);
    await load(next ?? undefined);
    setBusy(false);
  }

  return (
    <>
      {byDay(entries).map(([day, ofDay]) => (
        <section key={day} aria-label={day} className="mt-7">
          <h2 className="font-semibold tracking-normal">{day}</h2>
          <ul className="card mt-2 divide-y divide-edge px-5">
            {ofDay.map((entry) => (
              <li key={entry.id} className="flex gap-4 py-3.5">
                <time dateTime={entry.happened_at} className="text-faded tabular-nums">
                  {hour(entry.happened_at)}
                </time>
                <p className="min-w-0 flex-1 wrap-anywhere">
                  <strong>{entry.actor_email}</strong> {sentence(entry)}
                </p>
              </li>
            ))}
          </ul>
        </section>
      ))}
      {next === null && entries.length === 0 && (
        <p className="mt-7 text-faded">
          {person || action ? "No hay nada con esos filtros." : "Todavía no hay nada anotado."}
        </p>
      )}
      {error && (
        <p role="alert" className="mt-7 text-fault">
          {error}{" "}
          <button type="button" onClick={loadMore} disabled={busy} className="link">
            Reintentar
          </button>
        </p>
      )}
      {next && !error && (
        <button type="button" onClick={loadMore} disabled={busy} className="button-quiet mt-6">
          Ver más antiguos
        </button>
      )}
    </>
  );
}

function sentence(entry: ActivityEntry): ReactNode {
  const document = <strong>{entry.document_name}</strong>;
  switch (entry.action) {
    case "company_created":
      return "creó la empresa";
    case "member_joined":
      return "entró a la empresa";
    case "member_left":
      return "salió de la empresa";
    case "admin_granted":
      return (
        <>
          hizo administrador a <strong>{entry.person_email}</strong>
        </>
      );
    case "admin_revoked":
      // Sin nadie más: dejó de serlo por su cuenta.
      return entry.person_email ? (
        <>
          quitó como administrador a <strong>{entry.person_email}</strong>
        </>
      ) : (
        "dejó de administrar la empresa"
      );
    case "member_removed":
      return (
        <>
          quitó a <strong>{entry.person_email}</strong>
        </>
      );
    case "document_uploaded":
      return (
        <>
          subió {document}
          {entry.to_folder && ` a ${entry.to_folder}`}
        </>
      );
    case "document_replaced":
      return entry.previous_name === entry.document_name ? (
        <>reemplazó {document} por una versión nueva</>
      ) : (
        <>
          reemplazó <strong>{entry.previous_name}</strong> por{" "}
          {document}
        </>
      );
    case "document_moved":
      return (
        <>
          movió {document} de {entry.from_folder ?? "Sin carpeta"} a{" "}
          {entry.to_folder ?? "Sin carpeta"}
        </>
      );
    case "document_deleted":
      return (
        <>
          borró {document}
          {entry.from_folder && ` de ${entry.from_folder}`}
        </>
      );
  }
}

/** Siempre en hora de Argentina, esté donde esté quien mira. */
const format = (options: Intl.DateTimeFormatOptions) => {
  const { format } = new Intl.DateTimeFormat("es-AR", {
    timeZone: "America/Argentina/Buenos_Aires",
    ...options,
  });
  return (date: string | number) => format(new Date(date));
};
const hour = format({ hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const fullDate = format({ day: "numeric", month: "long", year: "numeric" });

const DAY = 24 * 60 * 60 * 1000;

/** Vienen del más nuevo al más viejo, y así quedan. */
function byDay(entries: ActivityEntry[]): [string, ActivityEntry[]][] {
  const today = fullDate(Date.now());
  const yesterday = fullDate(Date.now() - DAY);
  const days = new Map<string, ActivityEntry[]>();
  for (const entry of entries) {
    const date = fullDate(entry.happened_at);
    const day = date === today ? "Hoy" : date === yesterday ? "Ayer" : date;
    days.set(day, [...(days.get(day) ?? []), entry]);
  }
  return [...days];
}
