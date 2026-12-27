"use client";

import { type Ref, useEffect, useState } from "react";
import { type GeneratedFile, pageLabel, type Source } from "@/lib/api";
import type { Exchange as ExchangeData } from "@/lib/use-conversations";
import { FileCard } from "./file-card";
import { HIDDEN_NOTICE } from "./hidden-panel";
import { Icon } from "./icons";
import { OutdatedNotice } from "./outdated-notice";
import type { Shown } from "./workspace";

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
  shown?: Shown;
  onAsk: (question: string) => void;
  onShow: (item: Source | GeneratedFile) => void;
};

export function Exchange(props: Props) {
  const { exchange, ref, isLatest, busy, shown, onAsk, onShow } = props;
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
        {answer && !answer.hidden && (
          <>
            {answer.outdated.length > 0 && (
              <div className="mb-3">
                <OutdatedNotice names={answer.outdated} />
              </div>
            )}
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
                className={`${afterText.className} flex flex-wrap gap-2 text-sm`}
                style={afterText.style}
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
