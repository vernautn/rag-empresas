"use client";

import { useEffect, useRef } from "react";
import type { Source } from "@/lib/api";
import { type Conversation, isAnswering } from "@/lib/use-conversations";
import type { DocumentsState } from "@/lib/use-documents";
import { Composer } from "./composer";

type Props = {
  conversation?: Conversation;
  store: DocumentsState;
  attachedIds: string[];
  selected?: Source;
  onFiles: (files: File[]) => void;
  onAsk: (question: string) => void;
  onRetryLoad: () => void;
  onSelectSource: (source: Source) => void;
};

export function Chat(props: Props) {
  const { conversation, selected, onAsk, onRetryLoad, onSelectSource, ...rest } = props;
  const exchanges = conversation?.exchanges ?? [];
  const busy = conversation ? isAnswering(conversation) : false;
  const latest = useRef<HTMLElement>(null);

  // Muestra la última pregunta arriba, para leer la respuesta desde el principio.
  useEffect(() => {
    latest.current?.scrollIntoView({ block: "start" });
  }, [exchanges.length]);

  const composer = <Composer {...rest} busy={busy} onAsk={onAsk} />;

  if (conversation && !conversation.exchanges) {
    return (
      <div className="mx-auto w-full max-w-2xl px-4 pt-10">
        {conversation.loadError ? (
          <p role="alert" className="text-fault">
            {conversation.loadError}{" "}
            <button type="button" onClick={onRetryLoad} className="link">
              Reintentar
            </button>
          </p>
        ) : (
          <p className="text-faded">Abriendo el chat…</p>
        )}
      </div>
    );
  }

  if (exchanges.length === 0) {
    return (
      <div className="flex-1 overflow-y-auto px-4">
        <div className="mx-auto max-w-2xl pt-[24vh] pb-10">
          <h1 className="mb-8 text-center text-3xl font-semibold text-balance">
            ¿Qué necesitás saber?
          </h1>
          {composer}
          <p className="mt-4 text-center text-sm text-balance text-faded">
            {rest.store.documents?.length === 0
              ? "Todavía no hay documentos. Subí el primero con el botón + o arrastralo hasta acá."
              : "Cada respuesta sale de los documentos de la empresa y muestra de dónde se sacó."}
          </p>
        </div>
      </div>
    );
  }

  return (
    <>
      <div className="flex-1 overflow-y-auto px-4">
        <div aria-live="polite" className="mx-auto max-w-2xl pt-4 pb-10">
          {exchanges.map(({ key, question, answer, error }, index) => (
            <article
              key={key}
              ref={index === exchanges.length - 1 ? latest : undefined}
              className="scroll-mt-4 pb-8"
            >
              <h2 className="ml-auto w-fit max-w-[85%] rounded-2xl bg-hover px-4 py-2.5 break-words whitespace-pre-line">
                {question}
              </h2>
              <div className="mt-6 px-1">
                {answer && (
                  <>
                    <p className="leading-7 break-words whitespace-pre-line">
                      {answer.answer}
                    </p>
                    {answer.sources.length > 0 && (
                      <ul aria-label="Fuentes" className="mt-4 flex flex-wrap gap-2 text-sm">
                        {answer.sources.map((source, position) => (
                          <li key={position} className="max-w-full">
                            <button
                              type="button"
                              aria-pressed={source === selected}
                              onClick={() => onSelectSource(source)}
                              className="flex max-w-full gap-2 rounded-lg border border-edge bg-sheet px-3 py-1.5 text-left hover:bg-marker aria-pressed:bg-marker"
                            >
                              <span className="truncate">{source.filename}</span>
                              {source.page_number !== null && (
                                <span className="shrink-0 text-faded">
                                  pág. {source.page_number}
                                </span>
                              )}
                            </button>
                          </li>
                        ))}
                      </ul>
                    )}
                  </>
                )}
                {error && (
                  <div role="alert">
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
                {!answer && !error && (
                  <p className="text-faded motion-safe:animate-pulse">Buscando en los documentos…</p>
                )}
              </div>
            </article>
          ))}
        </div>
      </div>
      <div className="px-4 pb-3">
        <div className="mx-auto max-w-2xl">
          {composer}
          <p className="mt-2 text-center text-xs text-faded">
            La IA puede equivocarse. Revisá la fuente antes de usar un dato importante.
          </p>
        </div>
      </div>
    </>
  );
}
