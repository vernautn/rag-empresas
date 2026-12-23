"use client";

import { type Ref, useEffect, useState } from "react";
import type { Source } from "@/lib/api";
import type { Exchange as ExchangeData } from "@/lib/use-conversations";
import { FileCard } from "./file-card";

/** Las palabras aparecen de a una, pero una respuesta larga no tarda más que esto. */
const WORD_MS = 35;
const MAX_REVEAL_MS = 1800;
/** Después de esto, avisa que armar un archivo lleva más tiempo. */
const LONG_WAIT_MS = 9000;

type Props = {
  exchange: ExchangeData;
  ref?: Ref<HTMLElement>;
  isLatest: boolean;
  busy: boolean;
  selected?: Source;
  onAsk: (question: string) => void;
  onSelectSource: (source: Source) => void;
};

export function Exchange(props: Props) {
  const { exchange, ref, isLatest, busy, selected, onAsk, onSelectSource } = props;
  const { question, answer, error } = exchange;
  // Solo se anima lo que pasa a la vista, no un chat guardado que se vuelve a abrir.
  const [live] = useState(!answer && !error);

  const words = answer?.answer.split(/(\s+)/) ?? [];
  const step = Math.min(WORD_MS, MAX_REVEAL_MS / Math.max(words.length / 2, 1));
  // Lo que va debajo del texto entra cuando termina de aparecer.
  const afterText = {
    className: live ? "mt-4 animate-rise" : "mt-4",
    style: live ? { animationDelay: `${(words.length / 2) * step}ms` } : undefined,
  };

  return (
    <article
      ref={ref}
      // El alto deja lugar para que la pregunta suba al borde y la respuesta crezca debajo.
      className={`scroll-mt-4 pb-8 ${live && isLatest ? "min-h-[calc(100cqh-3.5rem)]" : ""}`}
    >
      <h2
        className={`ml-auto w-fit max-w-[85%] rounded-2xl bg-hover px-4 py-2.5 break-words whitespace-pre-line ${live ? "animate-rise" : ""}`}
      >
        {question}
      </h2>
      <div className="mt-6 px-1">
        {answer && (
          <>
            <p className="leading-7 break-words whitespace-pre-line">
              {live
                ? words.map((word, index) => (
                    // Los índices impares son los espacios.
                    <span
                      key={index}
                      className={index % 2 ? undefined : "animate-appear"}
                      style={{ animationDelay: `${(index / 2) * step}ms` }}
                    >
                      {word}
                    </span>
                  ))
                : answer.answer}
            </p>
            {answer.file && (
              <div {...afterText}>
                <FileCard file={answer.file} />
              </div>
            )}
            {answer.sources.length > 0 && (
              <ul
                aria-label="Fuentes"
                className={`${afterText.className} flex flex-wrap gap-2 text-sm`}
                style={afterText.style}
              >
                {answer.sources.map((source, position) => (
                  <li key={position} className="max-w-full">
                    <button
                      type="button"
                      aria-pressed={source === selected}
                      onClick={() => onSelectSource(source)}
                      className="flex max-w-full gap-2 rounded-lg border border-edge bg-sheet px-3 py-1.5 text-left transition-colors hover:bg-marker aria-pressed:bg-marker"
                    >
                      <span className="truncate">{source.filename}</span>
                      {source.page_number !== null && (
                        <span className="shrink-0 text-faded">pág. {source.page_number}</span>
                      )}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
        {error && (
          <div role="alert" className={live ? "animate-rise" : ""}>
            <p className="text-fault">{error}</p>
            <button
              type="button"
              disabled={busy}
              onClick={() => onAsk(question)}
              className="link mt-2 disabled:text-faded"
            >
              Preguntar de nuevo
            </button>
          </div>
        )}
        {!answer && !error && <Waiting />}
      </div>
    </article>
  );
}

function Waiting() {
  const [long, setLong] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setLong(true), LONG_WAIT_MS);
    return () => clearTimeout(timer);
  }, []);
  return (
    <p className="shimmer w-fit">
      {long
        ? "Sigo trabajando. Si pediste un archivo, puede tardar un par de minutos…"
        : "Buscando en los documentos…"}
    </p>
  );
}
