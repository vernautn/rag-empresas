import type { CompanyDocument, DocumentDate } from "@/lib/api";
import { longDate } from "./date-row";

type Props = {
  document: CompanyDocument;
  dates: DocumentDate[];
  /** Lleva a la pantalla de vencimientos. */
  onOpen: () => void;
  onSearch: () => void;
};

/** Los vencimientos de un documento, en su fila. */
export function DocumentDates({ document, dates, onOpen, onSearch }: Props) {
  const { status, dates_status, can_delete, more_dates } = document;
  if (status !== "ready") return null;
  const search = can_delete && (
    <button type="button" onClick={onSearch} className="link">
      {dates_status === "failed" ? "Reintentar" : "Buscar vencimientos"}
    </button>
  );
  const pending = dates.filter((date) => date.status !== "confirmed").length;

  return (
    <div className="mt-1 text-sm text-faded empty:hidden">
      {dates_status === "searching" && "Buscando vencimientos…"}
      {dates_status === "failed" && <>No se pudieron buscar los vencimientos. {search}</>}
      {dates_status === "none" && dates.length === 0 && search}
      {dates.length > 0 && (
        <details>
          <summary className="w-fit cursor-pointer font-medium hover:text-ink">
            {dates.length === 1 ? "1 vencimiento" : `${dates.length} vencimientos`}
            {pending > 0 && `, ${pending} para confirmar`}
          </summary>
          <ul className="mt-2 space-y-1">
            {dates.map(({ id, due_on, title }) => (
              <li key={id} className="break-words">
                <time dateTime={due_on} className="tabular-nums">
                  {longDate(due_on)}
                </time>
                : {title}
              </li>
            ))}
          </ul>
          {more_dates && <p className="mt-2">Puede tener más fechas que las que se muestran.</p>}
          <button type="button" onClick={onOpen} className="link mt-2">
            Ver en Vencimientos
          </button>
        </details>
      )}
    </div>
  );
}
