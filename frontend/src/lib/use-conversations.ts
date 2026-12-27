import { useCallback, useEffect, useRef, useState } from "react";
import {
  type Answer,
  askQuestion,
  deleteConversation,
  errorMessage,
  getExchanges,
  listConversations,
  type LongReading,
  type NewExchange,
  type Offer,
  type OnText,
  type ReadingChoice,
  readDocuments,
  renameConversation,
  type SavedConversation,
  type SavedExchange,
  TooLongError,
} from "./api";

export type Exchange = {
  key: string;
  /** Llega recién al guardarse. */
  id?: number;
  question: string;
  /** Lo que se escribió hasta ahora. Queda si se corta a la mitad. */
  partial?: string;
  answer?: Answer;
  error?: string;
  /** Si no es una pregunta sino leer documentos enteros: cuáles. */
  reading?: ReadingChoice[];
  /** Falló por ser demasiado largo: se puede elegir qué páginas. */
  tooLong?: LongReading;
  /** Falta elegir con qué documentos. No se guarda: al volver a abrir el chat ya no está. */
  offer?: Offer;
};

export type Conversation = {
  /** Fija desde que se crea en pantalla; `id` llega recién al guardarse. */
  key: string;
  id?: string;
  title: string;
  /** Los documentos elegidos para responder. Vacío: todos. */
  documentIds: string[];
  /** undefined: guardada, pero todavía sin abrir. */
  exchanges?: Exchange[];
  loadError?: string;
};

export function useConversations(companyId: string) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [listError, setListError] = useState<string>();
  const nextKey = useRef(0);
  /** La lectura más nueva que se aplicó en cada conversación. */
  const lastApplied = useRef<Record<string, number>>({});

  const change = (key: string, update: (conversation: Conversation) => Conversation) =>
    setConversations((all) => all.map((item) => (item.key === key ? update(item) : item)));

  /** Suma los que no estaban. Van al final: son más viejos que los que ya se muestran. */
  const add = useCallback(
    (saved: SavedConversation[]) =>
      setConversations((all) => [
        ...all,
        ...saved
          .filter(({ id }) => !all.some((item) => item.id === id))
          .map(({ id, title, document_ids }) => ({
            key: id,
            id,
            title,
            documentIds: document_ids ?? [],
          })),
      ]),
    [],
  );

  const refresh = useCallback(
    () =>
      listConversations(companyId).then(
        (saved) => {
          setListError(undefined);
          add(saved);
        },
        (cause) => setListError(errorMessage(cause)),
      ),
    [companyId, add],
  );
  useEffect(() => {
    void refresh();
  }, [refresh]);

  /**
   * Trae los mensajes de una conversación guardada. Si ya estaban, actualiza cuáles puede ver y
   * cuáles quedaron viejos: otra persona pudo cambiar una carpeta o reemplazar un documento.
   */
  async function load(key: string) {
    const id = conversations.find((item) => item.key === key)?.id;
    if (!id) return;
    const read = nextKey.current++;
    change(key, (item) => ({ ...item, loadError: undefined }));
    try {
      const saved = await getExchanges(companyId, id);
      // Una vieja que llega tarde volvería a mostrar lo que otra más nueva ya ocultó.
      if (lastApplied.current[key] > read) return;
      lastApplied.current[key] = read;
      change(key, (item) => ({
        ...item,
        exchanges: item.exchanges
          ? updateAnswers(item.exchanges, saved)
          : saved.map((exchange) => ({
              key: `saved-${exchange.id}`,
              id: exchange.id,
              question: exchange.question,
              answer: toAnswer(exchange),
            })),
      }));
    } catch (cause) {
      change(key, (item) => ({ ...item, loadError: errorMessage(cause) }));
    }
  }

  /** Pregunta en una conversación, o en una nueva si no se indica cuál. Devuelve su clave. */
  const ask = (question: string, documentIds: string[], key?: string) =>
    start({ question }, documentIds, key, (write, id) =>
      askQuestion(companyId, question, write, id, documentIds),
    );

  /** Resume un documento entero, o compara dos. `names` son los nombres de cada uno. */
  const read = (reading: ReadingChoice[], names: string[], key?: string) =>
    start(
      { question: names[1] ? `Compará ${names[0]} con ${names[1]}` : `Resumí ${names[0]}`, reading },
      reading.map(({ document_id }) => document_id),
      key,
      (write, id) => readDocuments(companyId, reading, write, id),
    );

  function start(
    asked: Pick<Exchange, "question" | "reading">,
    documentIds: string[],
    key: string | undefined,
    send: (onText: OnText, conversationId?: string) => Promise<NewExchange>,
  ): string {
    const { question } = asked;
    const current = conversations.find((item) => item.key === key);
    const conversationKey = current?.key ?? `new-${nextKey.current++}`;
    const exchange: Exchange = { key: `asked-${nextKey.current++}`, ...asked };
    setConversations((all) => [
      {
        ...(current ?? { key: conversationKey, title: question }),
        documentIds,
        exchanges: [...(current?.exchanges ?? []), exchange],
      },
      ...all.filter((item) => item.key !== conversationKey),
    ]);

    const update = (result: (exchange: Exchange) => Partial<Exchange>, id?: string) =>
      change(conversationKey, (item) => ({
        ...item,
        id: item.id ?? id,
        exchanges: item.exchanges?.map((other) =>
          other.key === exchange.key ? { ...other, ...result(other) } : other,
        ),
      }));
    const write = (text: string) =>
      update(({ partial = "" }) => ({ partial: partial + text }));
    // La IA ya no tiene en cuenta lo que se ocultó: que en pantalla tampoco siga.
    if (current) void load(current.key);
    const sent = nextKey.current++;
    send(write, current?.id).then(
      (saved) => {
        const { id, question, offer } = saved;
        update(
          () => ({ id, question, answer: toAnswer(saved), offer: offer ?? undefined }),
          saved.conversation_id,
        );
        // El chat se volvió a leer mientras tanto: esta puede ser de antes de perder el acceso.
        if (lastApplied.current[conversationKey] > sent) void load(conversationKey);
      },
      (cause) =>
        update(() => ({
          error: errorMessage(cause),
          tooLong: cause instanceof TooLongError ? cause.reading : undefined,
        })),
    );
    return conversationKey;
  }

  const setDocumentIds = (key: string, documentIds: string[]) =>
    change(key, (item) => ({ ...item, documentIds }));

  async function rename(key: string, title: string) {
    const id = conversations.find((item) => item.key === key)?.id;
    if (id) await renameConversation(companyId, id, title);
    change(key, (item) => ({ ...item, title }));
  }

  async function remove(key: string) {
    const id = conversations.find((item) => item.key === key)?.id;
    if (id) await deleteConversation(companyId, id);
    setConversations((all) => all.filter((item) => item.key !== key));
  }

  /** El servidor ya las quitó al borrar el documento; esto actualiza lo que está en pantalla. */
  function forgetDocument(documentId: string) {
    setConversations((all) =>
      all.map((item) => ({
        ...item,
        exchanges: item.exchanges?.map((exchange) =>
          exchange.answer
            ? {
                ...exchange,
                answer: {
                  ...exchange.answer,
                  sources: exchange.answer.sources.filter(
                    ({ document_id }) => document_id !== documentId,
                  ),
                },
              }
            : exchange,
        ),
      })),
    );
  }

  return {
    conversations,
    listError,
    refresh,
    add,
    load,
    ask,
    read,
    setDocumentIds,
    rename,
    remove,
    forgetDocument,
  };
}

const toAnswer = ({ answer, sources, file, hidden, outdated }: SavedExchange): Answer => ({
  answer,
  sources,
  file,
  hidden,
  outdated,
});

/** Las que siguen igual no se tocan: lo abierto al costado se reconoce por ser el mismo objeto. */
function updateAnswers(exchanges: Exchange[], saved: SavedExchange[]): Exchange[] {
  return exchanges.map((exchange) => {
    const found = saved.find(({ id }) => id === exchange.id);
    const { answer } = exchange;
    if (!found || !answer) return exchange;
    if (found.hidden !== answer.hidden) return { ...exchange, answer: toAnswer(found) };
    if (String(found.outdated) === String(answer.outdated)) return exchange;
    // Las fuentes de la versión anterior ya no están. El archivo que armó, sí.
    const kept = answer.sources.filter((source) =>
      found.sources.some(({ document_id }) => document_id === source.document_id),
    );
    return { ...exchange, answer: { ...answer, sources: kept, outdated: found.outdated } };
  });
}

export const isAnswering = ({ exchanges }: Conversation) =>
  Boolean(exchanges?.some(({ answer, error }) => !answer && !error));
