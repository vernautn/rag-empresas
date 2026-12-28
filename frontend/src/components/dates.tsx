"use client";

import { type FormEvent, type ReactNode, useState } from "react";
import { type DocumentDate, errorMessage, saveAs, type Source } from "@/lib/api";
import { calendarFile } from "@/lib/calendar";
import type { DatesState } from "@/lib/use-dates";
import { DateRow } from "./date-row";
import { Icon } from "./icons";

type Props = {
  isAdmin: boolean;
  store: DatesState;
  onShow: (source: Source) => void;
};

export function Dates({ isAdmin, store, onShow }: Props) {
  const { found, error, refresh, review, see } = store;
  const [saved, setSaved] = useState(false);
  const dates = found?.dates ?? [];
  const confirmed = dates.filter(({ status }) => status === "confirmed");
  const alerts = confirmed.filter(({ alert }) => alert);
  const seen = confirmed.filter(({ alert }) => !alert);
  const isPast = ({ due_on }: DocumentDate) => found !== undefined && due_on < found.today;
  const ahead = confirmed.filter((date) => !isPast(date));

  function addToCalendar(chosen: DocumentDate[]) {
    if (!found) return;
    const file = new Blob([calendarFile(chosen, found)], { type: "text/calendar" });
    saveAs(file, chosen.length === 1 ? `vencimiento ${chosen[0].due_on}.ics` : "vencimientos.ics");
    setSaved(true);
  }

  const list = (shown: DocumentDate[]) =>
    found && (
      <ul className="card mt-3 divide-y divide-edge px-5">
        {shown.map((date) => (
          <DateRow
            key={date.id}
            date={date}
            today={found.today}
            companyDays={found.notice_days}
            onReview={(change) => review(date.id, change)}
            onSee={() => see([date.id])}
            onCalendar={ahead.includes(date) ? () => addToCalendar([date]) : undefined}
            onShow={() =>
              onShow({
                document_id: date.document_id,
                filename: date.filename,
                page_number: date.page_number,
                content: [date.start_quote, date.quote].filter(Boolean).join("\n\n"),
              })
            }
          />
        ))}
      </ul>
    );

  return (
    <div className="flex-1 overflow-y-auto px-4">
      <div className="mx-auto max-w-2xl animate-rise py-10">
        <h1 className="text-4xl font-bold">Vencimientos</h1>
        <p className="mt-3 text-faded">
          Las fechas importantes que aparecen en tus documentos. Avisan acá, en la app, recién cuando
          alguien las confirma.
        </p>
        {error && (
          <p role="alert" className="mt-4 text-fault">
            {error}{" "}
            <button type="button" onClick={refresh} className="link">
              Reintentar
            </button>
          </p>
        )}
        {found && isAdmin && <NoticeDays key={found.notice_days} store={store} />}
        {ahead.length > 1 && (
          <button type="button" onClick={() => addToCalendar(ahead)} className="button-quiet mt-6">
            Agregar los {ahead.length} a mi calendario
          </button>
        )}
        <div role="status">
          {saved && (
            <p className="mt-4 rounded-control bg-soft px-4 py-3 text-sm">
              Se descargó un archivo. Abrilo para agregarlo a tu calendario. En Google Calendar, desde
              una computadora: Configuración, Importar y exportar, Importar. Si después cambia una
              fecha acá, volvé a agregarla: tu calendario no se entera solo.
            </p>
          )}
        </div>

        {found && dates.length === 0 && (
          <div className="card mt-6 border border-dashed border-edge px-6 py-12 text-center">
            <span className="mx-auto grid size-12 place-items-center rounded-full bg-soft text-pen">
              <Icon name="bell" />
            </span>
            <h2 className="mt-4 text-lg font-bold">Todavía no hay vencimientos</h2>
            <p className="mt-1 text-faded">
              Cuando subas un documento que diga cuándo vence algo, vas a poder confirmarlo acá.
            </p>
          </div>
        )}
        <Section title="Avisos" show={alerts.length > 0}>
          {list(alerts)}
        </Section>
        <Section title="Para confirmar" show={dates.length > confirmed.length}>
          {list(dates.filter(({ status }) => status !== "confirmed"))}
        </Section>
        <Section title="Próximos" show={seen.some((date) => !isPast(date))}>
          {list(seen.filter((date) => !isPast(date)))}
        </Section>
        <Section title="Ya vencieron" show={seen.some(isPast)}>
          {list(seen.filter(isPast).reverse())}
        </Section>
      </div>
    </div>
  );
}

function Section(props: { title: string; show: boolean; children: ReactNode }) {
  if (!props.show) return null;
  return (
    <section aria-label={props.title} className="mt-8">
      <h2 className="text-xl font-bold">{props.title}</h2>
      {props.children}
    </section>
  );
}

function NoticeDays({ store }: { store: DatesState }) {
  const current = String(store.found?.notice_days);
  const [days, setDays] = useState(current);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    await store.setNoticeDays(Number(days)).catch((cause) => setError(errorMessage(cause)));
    setBusy(false);
  }

  return (
    <form onSubmit={submit} className="mt-6">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <label htmlFor="notice-days">Avisar con</label>
        <input
          id="notice-days"
          type="number"
          required
          min={0}
          max={365}
          value={days}
          onChange={(event) => setDays(event.target.value)}
          className="field w-20! py-2 text-center"
        />
        días de anticipación
        {days !== current && (
          <button type="submit" disabled={busy} className="button">
            Guardar
          </button>
        )}
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm text-fault">
          {error}
        </p>
      )}
    </form>
  );
}
