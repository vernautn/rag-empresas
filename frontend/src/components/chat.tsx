"use client";

import { useEffect, useRef } from "react";
import type { Source } from "@/lib/api";
import { type Conversation, isAnswering } from "@/lib/use-conversations";
import type { DocumentsState } from "@/lib/use-documents";
import { Composer } from "./composer";
import { Exchange } from "./exchange";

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
  const shown = useRef(0);

  // Muestra la última pregunta arriba, para leer la respuesta desde el principio.
  useEffect(() => {
    const continuing = shown.current > 0;
    shown.current = exchanges.length;
    const smooth = continuing && !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    latest.current?.scrollIntoView({ block: "start", behavior: smooth ? "smooth" : "instant" });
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
          <p className="shimmer w-fit">Abriendo el chat…</p>
        )}
      </div>
    );
  }

  if (exchanges.length === 0) {
    return (
      <div className="flex-1 overflow-y-auto px-4">
        <div className="mx-auto max-w-2xl pt-[24vh] pb-10">
          <h1 className="mb-8 animate-rise text-center text-3xl font-semibold text-balance">
            ¿Qué necesitás saber?
          </h1>
          {composer}
          <p className="mt-4 animate-appear text-center text-sm text-balance text-faded">
            {rest.store.documents?.length === 0
              ? "Todavía no hay documentos. Subí el primero con el botón + o arrastralo hasta acá."
              : "Las respuestas salen de los documentos de la empresa. También podés pedir un Word o un Excel."}
          </p>
        </div>
      </div>
    );
  }

  return (
    <>
      <div className="[container-type:size] flex-1 overflow-y-auto px-4">
        <div aria-live="polite" className="mx-auto max-w-2xl pt-4 pb-10">
          {exchanges.map((exchange, index) => {
            const isLatest = index === exchanges.length - 1;
            return (
              <Exchange
                key={exchange.key}
                exchange={exchange}
                ref={isLatest ? latest : undefined}
                isLatest={isLatest}
                busy={busy}
                selected={selected}
                onAsk={onAsk}
                onSelectSource={onSelectSource}
              />
            );
          })}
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
