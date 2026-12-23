import { useCallback, useEffect, useRef, useState } from "react";
import {
  type Answer,
  askQuestion,
  deleteConversation,
  errorMessage,
  getExchanges,
  listConversations,
} from "./api";

export type Exchange = { key: string; question: string; answer?: Answer; error?: string };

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

  const change = (key: string, update: (conversation: Conversation) => Conversation) =>
    setConversations((all) => all.map((item) => (item.key === key ? update(item) : item)));

  const refresh = useCallback(
    () =>
      listConversations(companyId).then(
        (saved) => {
          setListError(undefined);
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
          ]);
        },
        (cause) => setListError(errorMessage(cause)),
      ),
    [companyId],
  );
  useEffect(() => {
    void refresh();
  }, [refresh]);

  /** Trae los mensajes de una conversación guardada, si todavía no están. */
  async function load(key: string) {
    const conversation = conversations.find((item) => item.key === key);
    if (!conversation?.id || conversation.exchanges) return;
    change(key, (item) => ({ ...item, loadError: undefined }));
    try {
      const saved = await getExchanges(companyId, conversation.id);
      const exchanges = saved.map(({ id, question, answer, sources, file }) => ({
        key: `saved-${id}`,
        question,
        answer: { answer, sources, file },
      }));
      change(key, (item) => ({ ...item, exchanges: item.exchanges ?? exchanges }));
    } catch (cause) {
      change(key, (item) => ({ ...item, loadError: errorMessage(cause) }));
    }
  }

  /** Pregunta en una conversación, o en una nueva si no se indica cuál. Devuelve su clave. */
  function ask(question: string, documentIds: string[], key?: string): string {
    const current = conversations.find((item) => item.key === key);
    const conversationKey = current?.key ?? `new-${nextKey.current++}`;
    const exchange: Exchange = { key: `asked-${nextKey.current++}`, question };
    setConversations((all) => [
      {
        ...(current ?? { key: conversationKey, title: question }),
        documentIds,
        exchanges: [...(current?.exchanges ?? []), exchange],
      },
      ...all.filter((item) => item.key !== conversationKey),
    ]);

    const finish = (result: Partial<Exchange>, id?: string) =>
      change(conversationKey, (item) => ({
        ...item,
        id: item.id ?? id,
        exchanges: item.exchanges?.map((other) =>
          other.key === exchange.key ? { ...other, ...result } : other,
        ),
      }));
    askQuestion(companyId, question, current?.id, documentIds).then(
      ({ answer, sources, file, conversation_id }) =>
        finish({ answer: { answer, sources, file } }, conversation_id),
      (cause) => finish({ error: errorMessage(cause) }),
    );
    return conversationKey;
  }

  const setDocumentIds = (key: string, documentIds: string[]) =>
    change(key, (item) => ({ ...item, documentIds }));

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
    load,
    ask,
    setDocumentIds,
    remove,
    forgetDocument,
  };
}

export const isAnswering = ({ exchanges }: Conversation) =>
  Boolean(exchanges?.some(({ answer, error }) => !answer && !error));
