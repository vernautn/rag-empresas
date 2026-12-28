"use client";

import { useEffect, useRef } from "react";
import type { Folder, GeneratedFile, ReadingChoice, Source } from "@/lib/api";
import { type Conversation, isAnswering } from "@/lib/use-conversations";
import type { DocumentsState } from "@/lib/use-documents";
import { Composer } from "./composer";
import { DemoStart } from "./demo";
import { Exchange } from "./exchange";
import type { Shown } from "./workspace";

type Props = {
  companyId: string;
  conversation?: Conversation;
  store: DocumentsState;
  folders: Folder[];
  scope: string[];
  attachedIds: string[];
  shown?: Shown;
  isDemo: boolean;
  /** Sin esto, no se pueden subir. */
  onFiles?: (files: File[]) => void;
  onScope: (ids: string[]) => void;
  onAsk: (question: string) => void;
  onRead: (reading: ReadingChoice[]) => void;
  onRetryLoad: () => void;
  onShow: (item: Source | GeneratedFile) => void;
};

export function Chat(props: Props) {
  const { conversation, shown: item, isDemo, onAsk, onRead, onRetryLoad, onShow, ...rest } = props;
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

  const composer = <Composer {...rest} busy={busy} onAsk={onAsk} onRead={onRead} />;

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
        <div className="mx-auto max-w-2xl pt-[22vh] pb-10">
          <h1 className="mb-8 animate-rise text-center text-4xl font-bold sm:text-5xl">
            ¿Qué necesitás saber?
          </h1>
          {composer}
          {isDemo ? (
            <DemoStart onAsk={onAsk} />
          ) : (
            <p className="mt-5 animate-appear text-center text-balance text-ink/80">
              {rest.store.documents?.length === 0
                ? "Todavía no hay documentos. Subí el primero con el botón + o arrastralo hasta acá."
                : "Las respuestas salen de los documentos de la empresa. También podés pedir un resumen, comparar dos o armar un archivo."}
            </p>
          )}
        </div>
      </div>
    );
  }

  return (
    <>
      <div className="[container-type:size] flex-1 overflow-y-auto px-4">
        {/* Lo que se está escribiendo no se lee en voz alta: se lee entero al terminar. */}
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
                shown={item}
                onAsk={onAsk}
                onRead={onRead}
                onShow={onShow}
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
