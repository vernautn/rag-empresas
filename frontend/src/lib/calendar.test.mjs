import assert from "node:assert/strict";
import { test } from "node:test";
import { calendarFile } from "./calendar.ts";

const COMPANY = { today: "2026-12-28", notice_days: 30, dates: [] };
const NOW = new Date("2026-12-28T15:04:05.678Z");
const RENT = {
  id: 7,
  due_on: "2027-02-28",
  title: "Vence el alquiler",
  filename: "contrato.pdf",
  notice_days: null,
};

/** Como lo lee un calendario: une las líneas cortadas. */
const read = (...dates) =>
  calendarFile(dates, COMPANY, NOW).replaceAll("\r\n ", "").split("\r\n");
const value = (lines, name) => lines.find((line) => line.startsWith(name))?.slice(name.length);

test("arma un evento de todo el día, con su aviso", () => {
  assert.deepEqual(read(RENT), [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//RAG Empresas//Vencimientos//ES",
    "BEGIN:VEVENT",
    "UID:vencimiento-7@rag-empresas",
    "SEQUENCE:29974504",
    "DTSTAMP:20261228T150405Z",
    "DTSTART;VALUE=DATE:20270228",
    "DTEND;VALUE=DATE:20270301",
    "SUMMARY:Vence el alquiler",
    'DESCRIPTION:Lo dice "contrato.pdf"\\, en RAG Empresas.',
    "TRANSP:TRANSPARENT",
    "BEGIN:VALARM",
    "ACTION:DISPLAY",
    "DESCRIPTION:Vence el alquiler",
    "TRIGGER:-PT711H", // 30 días antes, a las 9.
    "END:VALARM",
    "END:VEVENT",
    "END:VCALENDAR",
    "",
  ]);
});

test("avisa con la anticipación de la fecha o, si ya pasó, el mismo día", () => {
  const reminder = (changes) => value(read({ ...RENT, ...changes }), "TRIGGER:");
  assert.equal(reminder({ notice_days: 1 }), "-PT15H");
  assert.equal(reminder({ notice_days: 0 }), "PT9H");
  assert.equal(reminder({ due_on: "2027-01-28" }), "-PT711H"); // Avisa mañana.
  assert.equal(reminder({ due_on: "2027-01-27" }), "PT9H"); // Avisaba hoy.
  assert.equal(reminder({ due_on: "2026-12-28" }), "PT9H");
});

test("un título no puede agregar nada al evento", () => {
  const title = "Seguro\r\nATTENDEE:mailto:otro@example.com\nEND:VEVENT\r; a, b \\ c\u0000\u0085";
  const lines = read({ ...RENT, title, filename: "a\r\nURL:http://example.com.pdf" });
  assert.equal(
    value(lines, "SUMMARY:"),
    "Seguro\\nATTENDEE:mailto:otro@example.com\\nEND:VEVENT\\n\\; a\\, b \\\\ c",
  );
  assert.equal(lines.filter((line) => /^(ATTENDEE|URL)/.test(line)).length, 0);
  assert.equal(lines.filter((line) => line === "END:VEVENT").length, 1);
});

test("corta las líneas largas sin partir una letra", () => {
  const title = "Vencimiento de la señalización 🚧 ".repeat(6).trim();
  const file = calendarFile([{ ...RENT, title }], COMPANY, NOW);
  for (const line of file.split("\r\n")) assert.ok(Buffer.byteLength(line) <= 75, line);
  assert.ok(!file.includes("\ufffd"));
  assert.equal(value(read({ ...RENT, title }), "SUMMARY:"), title);
});

test("van todas las fechas en un solo archivo", () => {
  const lines = read(RENT, { ...RENT, id: 8, due_on: "2027-12-31" });
  assert.equal(lines.filter((line) => line === "BEGIN:VCALENDAR").length, 1);
  assert.deepEqual(
    lines.filter((line) => /^(UID|DTEND)/.test(line)),
    [
      "UID:vencimiento-7@rag-empresas",
      "DTEND;VALUE=DATE:20270301",
      "UID:vencimiento-8@rag-empresas",
      "DTEND;VALUE=DATE:20280101",
    ],
  );
});
