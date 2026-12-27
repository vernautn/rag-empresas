"use client";

import { useEffect, useEffectEvent, useState } from "react";
import {
  downloadFile,
  errorMessage,
  type FileFormat,
  type FilePreview,
  type GeneratedFile,
  getFilePreview,
  type SheetPreview,
  type WordPreview,
} from "@/lib/api";
import { FORMAT, withoutExtension } from "./file-card";
import { Icon } from "./icons";
import { OutdatedNotice } from "./outdated-notice";
import { SidePanel } from "./side-panel";

type Props = {
  file: GeneratedFile;
  /** Los documentos que usó y después se reemplazaron. */
  outdated: string[];
  /** Vuelve a leer el chat: si falló por perder el acceso, este panel se reemplaza por el aviso. */
  onError: () => Promise<void>;
  onClose: () => void;
};

/** Muestra un archivo que armó la IA y permite descargarlo. */
export function FilePanel({ file, outdated, onError, onClose }: Props) {
  const [loaded, setLoaded] = useState<{ path: string; preview?: FilePreview; error?: string }>();
  const [downloading, setDownloading] = useState<FileFormat>();
  const [downloadError, setDownloadError] = useState<{ path: string; message: string }>();
  // Si se pasa de un archivo a otro, lo del anterior no se muestra.
  const current = loaded?.path === file.path ? loaded : undefined;

  const [attempt, setAttempt] = useState(0);
  const onPreviewError = useEffectEvent(onError);
  useEffect(() => {
    let old = false; // Se abrió otro archivo, o se reintentó.
    const finish = (result: { preview?: FilePreview; error?: string }) => {
      if (!old) setLoaded({ path: file.path, ...result });
    };
    void getFilePreview(file).then(
      (preview) => finish({ preview }),
      async (cause) => {
        await onPreviewError();
        finish({ error: errorMessage(cause) });
      },
    );
    return () => {
      old = true;
    };
  }, [file, attempt]);

  async function download(format: FileFormat) {
    setDownloading(format);
    setDownloadError(undefined);
    try {
      await downloadFile(file, format);
    } catch (cause) {
      await onError();
      setDownloadError({ path: file.path, message: errorMessage(cause) });
    }
    setDownloading(undefined);
  }

  return (
    <SidePanel
      subject={file}
      label="Archivo"
      title={withoutExtension(file.name)}
      subtitle={FORMAT[file.formats[0]]}
      wide
      onClose={onClose}
      actions={
        <div className="flex shrink-0 gap-2">
          {file.formats.map((format, index) => (
            <button
              key={format}
              type="button"
              disabled={Boolean(downloading)}
              onClick={() => download(format)}
              aria-label={`Descargar en ${FORMAT[format]}`}
              title={`Descargar en ${FORMAT[format]}`}
              className={`${index ? "button-quiet" : "button"} flex items-center gap-2 px-4`}
            >
              <Icon name="download" />
              {downloading === format ? "Bajando…" : FORMAT[format]}
            </button>
          ))}
        </div>
      }
    >
      {outdated.length > 0 && (
        <div className="border-b border-edge px-6 py-3">
          <OutdatedNotice names={outdated} />
        </div>
      )}
      {downloadError?.path === file.path && (
        <p role="alert" className="border-b border-edge bg-fault-soft px-6 py-3 text-fault">
          {downloadError.message}
        </p>
      )}
      {!current && <p className="shimmer m-6 w-fit">Abriendo el archivo…</p>}
      {current?.error && (
        <p role="alert" className="m-6 text-fault">
          {current.error}{" "}
          <button
            type="button"
            onClick={() => setAttempt((last) => last + 1)}
            className="link"
          >
            Reintentar
          </button>
        </p>
      )}
      {current?.preview?.format === "xlsx" && (
        <Sheets key={file.path} sheets={current.preview.sheets} />
      )}
      {current?.preview?.format === "docx" && <Page document={current.preview} />}
    </SidePanel>
  );
}

const CELL = "border-r border-b border-edge px-3 py-2 align-top whitespace-pre-line";

function Sheets({ sheets }: { sheets: SheetPreview[] }) {
  const [selected, setSelected] = useState(0);
  const { headers, numeric, rows, total } = sheets[selected];
  const align = (index: number) => (numeric[index] ? "text-right tabular-nums" : "text-left");
  return (
    <>
      <div
        tabIndex={0}
        role="group"
        aria-label="Contenido"
        className="min-h-0 flex-1 animate-appear overflow-auto -outline-offset-2"
      >
        {/* Con bordes separados, el encabezado conserva los suyos al quedar fijo. */}
        <table className="min-w-full border-separate border-spacing-0 text-[0.9375rem]">
          <thead className="sticky top-0">
            <tr>
              <th className={`${CELL} bg-soft`}>
                <span className="sr-only">Fila</span>
              </th>
              {headers.map((header, index) => (
                <th key={index} scope="col" className={`${CELL} bg-soft font-bold ${align(index)}`}>
                  {header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, line) => (
              <tr key={line}>
                <td className={`${CELL} bg-page text-center text-sm text-faded tabular-nums`}>
                  {line + 2}
                </td>
                {row.map((cell, index) => (
                  <td key={index} className={`${CELL} ${align(index)}`}>
                    {/* Solo lo largo se parte en renglones. */}
                    <div className={`w-max max-w-72 break-words ${numeric[index] ? "ml-auto" : ""}`}>{cell}</div>
                  </td>
                ))}
              </tr>
            ))}
            {total && (
              <tr className="font-bold">
                <td className={`${CELL} bg-page text-center text-sm font-normal text-faded`}>
                  {rows.length + 2}
                </td>
                {total.map((cell, index) => (
                  <td key={index} className={`${CELL} ${align(index)}`}>
                    {cell}
                  </td>
                ))}
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {sheets.length > 1 && (
        <div
          role="group"
          aria-label="Hojas"
          className="flex shrink-0 gap-1 overflow-x-auto border-t border-edge p-2"
        >
          {sheets.map(({ name }, index) => (
            <button
              key={index}
              type="button"
              aria-pressed={index === selected}
              onClick={() => setSelected(index)}
              className="min-h-10 shrink-0 rounded-control px-4 font-semibold text-faded transition-colors hover:bg-page aria-pressed:bg-soft aria-pressed:text-ink"
            >
              {name}
            </button>
          ))}
        </div>
      )}
    </>
  );
}

function Page({ document }: { document: WordPreview }) {
  const { title, blocks, sources } = document;
  return (
    <div
      tabIndex={0}
      role="group"
      aria-label="Contenido"
      className="min-h-0 flex-1 overflow-y-auto bg-page p-3 -outline-offset-2 sm:p-6"
    >
      <article className="mx-auto max-w-2xl animate-appear rounded-md bg-sheet px-6 py-10 break-words shadow-float sm:px-12 sm:py-14">
        <h3 className="border-b border-edge pb-4 text-3xl font-bold tracking-tight text-balance">
          {title}
        </h3>
        {blocks.map(({ type, text, table, references }, index) => {
          const cited = references.length > 0 && (
            <span className="text-xs text-faded"> [{references.join(", ")}]</span>
          );
          if (type === "heading") {
            return (
              <h4 key={index} className="mt-8 text-xl font-bold">
                {text}
              </h4>
            );
          }
          if (type === "table") {
            return (
              <div key={index} className="mt-5">
                {text && <p className="mb-2 font-semibold">{text}</p>}
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-left text-[0.9375rem]">
                    <tbody>
                      {table.map((row, line) => (
                        <tr key={line} className={line === 0 ? "bg-soft font-bold" : ""}>
                          {row.map((cell, column) => (
                            <td
                              key={column}
                              className="border border-edge px-3 py-2 align-top whitespace-pre-line"
                            >
                              {cell}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {cited}
              </div>
            );
          }
          return (
            <p
              key={index}
              className={`leading-7 whitespace-pre-line ${type === "bullet" ? "mt-2 ml-5 list-item list-disc" : "mt-4"}`}
            >
              {text}
              {cited}
            </p>
          );
        })}
        {sources.length > 0 && (
          <>
            <h4 className="mt-8 text-xl font-bold">Fuentes</h4>
            {sources.map((source, index) => (
              <p key={index} className="mt-2">
                [{index + 1}] {source}
              </p>
            ))}
          </>
        )}
      </article>
    </div>
  );
}
