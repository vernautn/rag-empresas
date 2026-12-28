import type { CompanyDates, DocumentDate } from "./api";

const DAY_MS = 24 * 60 * 60 * 1000;
const MAX_LINE_BYTES = 75;

/** Esas fechas en un archivo .ics, que abre cualquier calendario (RFC 5545). */
export function calendarFile(dates: DocumentDate[], company: CompanyDates, now = new Date()): string {
  const lines = dates.flatMap((date) => [
    "BEGIN:VEVENT",
    // Siempre el mismo: si se corrige y se vuelve a agregar, es el mismo evento con más número.
    `UID:vencimiento-${date.id}@rag-empresas`,
    `SEQUENCE:${Math.floor(now.getTime() / 60_000)}`,
    `DTSTAMP:${now.toISOString().replace(/[-:]|\.\d+/g, "")}`,
    `DTSTART;VALUE=DATE:${compact(Date.parse(date.due_on))}`,
    `DTEND;VALUE=DATE:${compact(Date.parse(date.due_on) + DAY_MS)}`,
    `SUMMARY:${escape(date.title)}`,
    `DESCRIPTION:${escape(`Lo dice "${date.filename}", en RAG Empresas.`)}`,
    "TRANSP:TRANSPARENT", // Es para acordarse: no ocupa el día.
    "BEGIN:VALARM",
    "ACTION:DISPLAY",
    `DESCRIPTION:${escape(date.title)}`,
    `TRIGGER:${reminder(date, company)}`,
    "END:VALARM",
    "END:VEVENT",
  ]);
  return ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//RAG Empresas//Vencimientos//ES", ...lines]
    .concat("END:VCALENDAR")
    .map((line) => `${fold(line)}\r\n`)
    .join("");
}

/** A las 9, con la anticipación elegida. Si ese día ya pasó, el mismo día que vence. */
function reminder(date: DocumentDate, { today, notice_days }: CompanyDates): string {
  const days = date.notice_days ?? notice_days;
  const isAhead = Date.parse(date.due_on) - days * DAY_MS > Date.parse(today);
  // Se cuenta desde las 0 horas del día que vence.
  return isAhead && days > 0 ? `-PT${days * 24 - 9}H` : "PT9H";
}

const compact = (time: number) => new Date(time).toISOString().slice(0, 10).replaceAll("-", "");

/** Sin esto, un título podría cortar la línea y agregar otras cosas al evento. */
const escape = (text: string) =>
  text
    .replace(/[\\;,]/g, "\\$&")
    .replace(/\r\n|\r|\n/g, "\\n")
    .replace(/\p{Cc}/gu, "");

/** Las líneas largas siguen en otra que empieza con un espacio. Se mide en bytes: "ñ" ocupa dos. */
function fold(line: string): string {
  const encoder = new TextEncoder();
  let folded = "";
  let size = 0;
  for (const char of line) {
    const bytes = encoder.encode(char).length;
    if (size + bytes > MAX_LINE_BYTES) {
      folded += "\r\n ";
      size = 1;
    }
    folded += char;
    size += bytes;
  }
  return folded;
}
