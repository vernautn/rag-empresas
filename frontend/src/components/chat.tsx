"use client";

import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";
import { type Answer, askQuestion, errorMessage, type Source } from "@/lib/api";

type Exchange = { id: number; question: string; answer?: Answer; error?: string };

type Props = {
  companyId: string;
  selected?: Source;
  onSelectSource: (source: Source) => void;
};

export function Chat({ companyId, selected, onSelectSource }: Props) {
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const nextId = useRef(0);
  const latest = useRef<HTMLElement>(null);

  // Muestra la última pregunta arriba, para leer la respuesta desde el principio.
  useEffect(() => {
    latest.current?.scrollIntoView({ block: "start" });
  }, [exchanges]);

  async function ask(question: string) {
    const id = nextId.current++;
    setBusy(true);
    setExchanges((all) => [...all, { id, question }]);
    let result: Partial<Exchange>;
    try {
      result = { answer: await askQuestion(companyId, question) };
    } catch (cause) {
      result = { error: errorMessage(cause) };
    }
    setExchanges((all) => all.map((item) => (item.id === id ? { ...item, ...result } : item)));
    setBusy(false);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const question = draft.trim();
    if (!question || busy) return;
    setDraft("");
    void ask(question);
  }

  function submitOnEnter(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  }

  return (
    <>
      <div className="flex-1 overflow-y-auto px-5">
        <div aria-live="polite" className="mx-auto max-w-2xl py-8">
          {exchanges.length === 0 && (
            <div className="pt-[14vh]">
              <h2 className="headline text-4xl">¿Qué necesitás saber?</h2>
              <p className="mt-4 max-w-[52ch] text-faded">
                Escribí la pregunta con tus palabras. La respuesta sale de los documentos cargados y
                trae el pasaje de donde se sacó.
              </p>
            </div>
          )}
          {exchanges.map(({ id, question, answer, error }, index) => (
            <article
              key={id}
              ref={index === exchanges.length - 1 ? latest : undefined}
              className="scroll-mt-6 pb-10"
            >
              <h2 className="headline text-2xl break-words whitespace-pre-line">{question}</h2>
              {answer && (
                <>
                  <p className="mt-3 leading-7 break-words whitespace-pre-line">{answer.answer}</p>
                  {answer.sources.length > 0 && (
                    <ul aria-label="Fuentes" className="mt-4 flex flex-wrap gap-2 text-sm">
                      {answer.sources.map((source, position) => (
                        <li key={position} className="max-w-full">
                          <button
                            type="button"
                            aria-pressed={source === selected}
                            onClick={() => onSelectSource(source)}
                            className="flex max-w-full gap-2 rounded-sm bg-sheet px-3 py-1.5 text-left hover:bg-marker aria-pressed:bg-marker"
                          >
                            <span className="truncate font-medium">{source.filename}</span>
                            {source.page_number !== null && (
                              <span className="shrink-0">pág. {source.page_number}</span>
                            )}
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </>
              )}
              {error && (
                <div role="alert" className="mt-3">
                  <p className="text-fault">{error}</p>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => ask(question)}
                    className="mt-2 text-pen underline underline-offset-4 disabled:text-faded"
                  >
                    Preguntar de nuevo
                  </button>
                </div>
              )}
              {!answer && !error && <p className="mt-3 text-faded">Buscando en los documentos…</p>}
            </article>
          ))}
        </div>
      </div>

      <form onSubmit={submit} className="px-5 pb-5">
        <div className="mx-auto flex max-w-2xl items-end gap-3 rounded-md border border-edge bg-sheet p-2 focus-within:border-pen">
          <textarea
            aria-label="Tu pregunta"
            placeholder="¿Cuándo vence el contrato con…?"
            rows={2}
            maxLength={2000}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={submitOnEnter}
            className="min-w-0 flex-1 resize-none bg-transparent px-2 py-1.5 outline-none placeholder:text-faded"
          />
          <button type="submit" disabled={busy || !draft.trim()} className="button">
            Preguntar
          </button>
        </div>
      </form>
    </>
  );
}
