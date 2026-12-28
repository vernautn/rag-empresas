"use client";

import { type FormEvent, useState } from "react";
import { type DateReview, type DocumentDate, errorMessage, pageLabel } from "@/lib/api";
import { ConfirmButton } from "./confirm-button";

type Props = {
  date: DocumentDate;
  today: string;
  /** Los días de anticipación de la empresa. */
  companyDays: number;
  onReview: (review: DateReview) => Promise<void>;
  onSee: () => Promise<void>;
  /** Si todavía no venció y está confirmada. */
  onCalendar?: () => void;
  /** Abre al costado la frase de donde salió. */
  onShow: () => void;
};

const PLAIN_BUTTON =
  "rounded-full px-3 py-1.5 text-sm font-medium text-faded transition-colors hover:bg-soft hover:text-ink";

export function DateRow({ date, today, companyDays, onReview, onSee, onCalendar, onShow }: Props) {
  const { title, due_on, status, alert } = date;
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const page = pageLabel(date);
  const pending = status !== "confirmed";

  async function attempt(action: () => Promise<void>) {
    setBusy(true);
    setError(undefined);
    await action().catch((cause) => setError(errorMessage(cause)));
    setBusy(false);
  }

  return (
    <li className="py-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4">
        <h3 className="min-w-0 font-semibold break-words">{title}</h3>
        <p className="tabular-nums">
          <time dateTime={due_on}>{longDate(due_on)}</time>
        </p>
      </div>
      <p className="mt-0.5 text-sm text-faded">
        {[howFar(due_on, today), date.calculated && "fecha calculada"].filter(Boolean).join(", ")}
      </p>
      {status === "review" && (
        <p className="mt-2 rounded-control bg-wait-soft px-3 py-2 text-sm text-wait">
          Estaba confirmada, pero la versión nueva del documento ya no dice lo mismo. Fijate si sigue
          valiendo.
        </p>
      )}
      {pending && (
        <blockquote className="mt-2 border-l-2 border-marker pl-3 text-[0.9375rem] break-words">
          {date.start_quote && <p>{date.start_quote}</p>}
          <p>{date.quote}</p>
        </blockquote>
      )}
      <button
        type="button"
        onClick={onShow}
        className="link mt-1.5 max-w-full text-left text-sm break-words"
      >
        {date.filename}
        {page && `, ${page}`}
      </button>

      {editing ? (
        <EditForm
          date={date}
          companyDays={companyDays}
          onSave={async (review) => {
            await onReview(review);
            setEditing(false);
          }}
          onClose={() => setEditing(false)}
        />
      ) : (
        (date.can_edit || alert || onCalendar) && (
          <div
            className={`mt-2 flex flex-wrap items-center gap-2 ${pending || alert ? "" : "-ml-3"}`}
          >
            {pending && (
              <button
                type="button"
                disabled={busy}
                aria-label={`Confirmar ${title}`}
                onClick={() => attempt(() => onReview({ status: "confirmed" }))}
                className="button"
              >
                Confirmar
              </button>
            )}
            {alert && (
              <button
                type="button"
                disabled={busy}
                aria-label={`Marcar como visto ${title}`}
                onClick={() => attempt(onSee)}
                className="button-quiet"
              >
                Marcar como visto
              </button>
            )}
            {onCalendar && (
              <button
                type="button"
                aria-label={`Agregar a mi calendario ${title}`}
                onClick={onCalendar}
                className={PLAIN_BUTTON}
              >
                Agregar a mi calendario
              </button>
            )}
            {date.can_edit && (
              <>
                <button
                  type="button"
                  aria-label={`Corregir ${title}`}
                  onClick={() => setEditing(true)}
                  className={PLAIN_BUTTON}
                >
                  Corregir
                </button>
                <ConfirmButton
                  action="Descartar"
                  subject={title}
                  onConfirm={() => onReview({ status: "dismissed" })}
                />
              </>
            )}
          </div>
        )
      )}
      {error && (
        <p role="alert" className="mt-2 text-sm text-fault">
          {error}
        </p>
      )}
    </li>
  );
}

type EditProps = {
  date: DocumentDate;
  companyDays: number;
  onSave: (review: DateReview) => Promise<void>;
  onClose: () => void;
};

/** Guardar también la confirma: quien la corrigió, ya la miró. */
function EditForm({ date, companyDays, onSave, onClose }: EditProps) {
  const [title, setTitle] = useState(date.title);
  const [dueOn, setDueOn] = useState(date.due_on);
  const [days, setDays] = useState(date.notice_days?.toString() ?? "");
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      const notice_days = days === "" ? null : Number(days);
      await onSave({ status: "confirmed", title, due_on: dueOn, notice_days });
    } catch (cause) {
      setError(errorMessage(cause));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="mt-3 animate-rise rounded-control bg-page p-4 text-sm">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="font-semibold sm:col-span-2">
          Qué vence
          <input
            autoFocus
            required
            maxLength={120}
            autoComplete="off"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            className="field mt-1 font-normal"
          />
        </label>
        <label className="font-semibold">
          Fecha
          <input
            type="date"
            required
            min="2000-01-01"
            max="2200-01-01"
            value={dueOn}
            onChange={(event) => setDueOn(event.target.value)}
            className="field mt-1 font-normal"
          />
        </label>
        <label className="font-semibold">
          Días de anticipación
          <input
            type="number"
            min={0}
            max={365}
            placeholder={`${companyDays}, como las demás`}
            value={days}
            onChange={(event) => setDays(event.target.value)}
            className="field mt-1 font-normal"
          />
        </label>
      </div>
      {error && (
        <p role="alert" className="mt-3 text-fault">
          {error}
        </p>
      )}
      <div className="mt-4 flex flex-wrap gap-2">
        <button type="submit" disabled={busy} className="button">
          {date.status === "confirmed" ? "Guardar" : "Guardar y confirmar"}
        </button>
        <button type="button" onClick={onClose} className="button-quiet">
          Cancelar
        </button>
      </div>
    </form>
  );
}

const DAY_MS = 24 * 60 * 60 * 1000;

function howFar(dueOn: string, today: string): string {
  // Las dos sin hora: en hora universal, la cuenta da justa.
  const days = Math.round((Date.parse(dueOn) - Date.parse(today)) / DAY_MS);
  if (days === 0) return "Es hoy";
  if (days === 1) return "Es mañana";
  if (days === -1) return "Venció ayer";
  return days < 0 ? `Venció hace ${-days} días` : `Faltan ${days} días`;
}

/** Se lee como local, para que no se corra un día. */
export const longDate = (date: string) =>
  new Date(`${date}T00:00`).toLocaleDateString("es-AR", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
