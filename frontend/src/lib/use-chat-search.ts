import { useEffect, useState } from "react";
import { errorMessage, type FoundConversation, searchConversations } from "./api";

/** Para no buscar con cada letra. */
const TYPING_MS = 300;

type Result = { text: string; found?: FoundConversation[]; error?: string };

/** `onFound` recibe los chats encontrados, que pueden no estar en la lista. */
export function useChatSearch(companyId: string, onFound: (found: FoundConversation[]) => void) {
  const [text, setText] = useState("");
  const [result, setResult] = useState<Result>();
  const [attempt, setAttempt] = useState(0);
  const wanted = text.trim();

  useEffect(() => {
    if (!wanted) return;
    let current = true;
    const timer = setTimeout(async () => {
      let next: Result;
      try {
        next = { text: wanted, found: await searchConversations(companyId, wanted) };
      } catch (cause) {
        next = { text: wanted, error: errorMessage(cause) };
      }
      // Ya se está buscando otra cosa.
      if (!current) return;
      if (next.found) onFound(next.found);
      setResult(next);
    }, TYPING_MS);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [companyId, wanted, attempt, onFound]);

  return {
    text,
    setText(next: string) {
      setText(next);
      if (!next.trim()) setResult(undefined);
    },
    active: Boolean(wanted),
    searching: result?.text !== wanted,
    /** Mientras se busca, lo anterior. */
    found: result?.found,
    error: result?.error,
    retry() {
      setResult(undefined);
      setAttempt((count) => count + 1);
    },
  };
}
