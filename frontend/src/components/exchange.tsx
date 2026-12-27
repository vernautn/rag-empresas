"use client";

import { type Ref, useEffect, useState } from "react";
import { type GeneratedFile, pageLabel, type ReadingChoice, type Source } from "@/lib/api";
import type { Exchange as ExchangeData } from "@/lib/use-conversations";
import { FileCard } from "./file-card";
import { HIDDEN_NOTICE } from "./hidden-panel";
import { Icon } from "./icons";
import { OutdatedNotice } from "./outdated-notice";
import { OfferedDocuments, PageRanges } from "./reading-choices";
import type { Shown } from "./workspace";

/** Después de esto, avisa que armar un archivo lleva más tiempo. */
const LONG_WAIT_MS = 9000;

type Props = {
  exchange: ExchangeData;
  ref?: Ref<HTMLElement>;
  isLatest: boolean;
  busy: boolean;
  shown?: Shown;
  onAsk: (question: string) => void;
  onRead: (reading: ReadingChoice[]) => void;
  onShow: (item: Source | GeneratedFile) => void;
};

export function Exchange(props: Props) {
  const { exchange, ref, isLatest, busy, shown, onAsk, onRead, onShow } = props;
  const { question, partial, answer, error, reading, tooLong, offer } = exchange;
  // Solo se anima lo que pasa a la vista, no un chat guardado que se vuelve a abrir.
  const [live] = useState(!answer && !error);
  const text = answer ? answer.answer : partial;
  const writing = !answer && !error;
  const afterText = live ? "mt-4 animate-rise" : "mt-4";

  return (
    <article
      ref={ref}
      // El alto deja lugar para que la pregunta suba al borde y la respuesta crezca debajo.
      className={`scroll-mt-4 pb-8 ${live && isLatest ? "min-h-[calc(100cqh-3.5rem)]" : ""}`}
    >
      <h2
        className={`ml-auto w-fit max-w-[85%] rounded-card rounded-br-tail bg-soft px-4 py-2.5 tracking-normal text-wrap break-words whitespace-pre-line ${live ? "animate-rise" : ""}`}
      >
        {question}
      </h2>
      <div className="card mt-3 w-fit max-w-full rounded-bl-tail px-5 py-4">
        {answer?.hidden && (
          <p className="flex gap-2.5 text-faded">
            <Icon name="lock" />
            {HIDDEN_NOTICE}
          </p>
        )}
        {answer && !answer.hidden && answer.outdated.length > 0 && (
          <div className="mb-3">
            <OutdatedNotice names={answer.outdated} />
          </div>
        )}
        {text && (
          // Mientras se escribe, un lector de pantalla leería cada palabra suelta.
          <p aria-hidden={writing} className="leading-7 break-words whitespace-pre-line">
            {live
              ? text.split(/(\s+)/).map((word, index) => (
                  <span key={index} className="animate-appear">
                    {word}
                  </span>
                ))
              : text}
          </p>
        )}
        {writing &&
          (text ? (
            <p className="sr-only">Escribiendo la respuesta…</p>
          ) : (
            <Waiting reading={Boolean(reading)} />
          ))}
        {answer && !answer.hidden && (
          <>
            {answer.file && (
              <div className={afterText}>
                <FileCard
                  file={answer.file}
                  open={answer.file === shown}
                  onOpen={() => answer.file && onShow(answer.file)}
                />
              </div>
            )}
            {answer.sources.length > 0 && (
              <ul
                aria-label="Fuentes"
                className={`${afterText} flex flex-wrap gap-2 text-sm`}
              >
                {answer.sources.map((source, position) => (
                  <li key={position} className="max-w-full">
                    <button
                      type="button"
                      aria-pressed={source === shown}
                      onClick={() => onShow(source)}
                      className="flex max-w-full gap-2 rounded-full bg-page px-3.5 py-1.5 text-left font-medium transition-colors hover:bg-marker aria-pressed:bg-marker"
                    >
                      <span className="truncate">{source.filename}</span>
                      {pageLabel(source) && (
                        <span className="shrink-0 text-faded">{pageLabel(source)}</span>
                      )}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
        {offer && !answer?.hidden && <OfferedDocuments offer={offer} busy={busy} onRead={onRead} />}
        {error && (
          <div role="alert" className={`${text ? "mt-3" : ""} ${live ? "animate-rise" : ""}`}>
            <p className="text-fault">{error}</p>
            {!tooLong && (
              <button
                type="button"
                disabled={busy}
                onClick={() => (reading ? onRead(reading) : onAsk(question))}
                className="link mt-2 disabled:text-faded"
              >
                {reading ? "Probar de nuevo" : "Preguntar de nuevo"}
              </button>
            )}
          </div>
        )}
        {tooLong && <PageRanges reading={tooLong} busy={busy} onRead={onRead} />}
      </div>
    </article>
  );
}

function Waiting({ reading }: { reading: boolean }) {
  const [long, setLong] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setLong(true), LONG_WAIT_MS);
    return () => clearTimeout(timer);
  }, []);
  return (
    <p className="shimmer w-fit">
      {long
        ? "Sigo trabajando. Leer documentos enteros puede tardar un par de minutos…"
        : reading
          ? "Leyendo todo el texto…"
          : "Buscando en los documentos…"}
    </p>
  );
}
