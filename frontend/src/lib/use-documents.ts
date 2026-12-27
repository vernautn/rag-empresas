import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  type CompanyDocument,
  deleteDocument,
  discardReplacement,
  type Duplicate,
  DuplicateError,
  errorMessage,
  listDocuments,
  moveDocument,
  searchDates,
  uploadDocument,
} from "./api";

const MAX_BYTES = 20 * 1024 * 1024;
const TOO_LARGE = "Supera el máximo de 20 MB";
const POLL_MS = 3000;

export const STATUS = {
  pending: "En espera",
  processing: "Leyendo…",
  ready: "Listo",
  failed: "No se pudo leer",
};

export type Rejection = { name: string; reason: string };

export type Decision = "replace" | "keep" | "cancel";

/** Lo que se le pregunta a la persona cuando ya hay uno con ese nombre. */
export type DuplicateQuestion = {
  key: number;
  duplicate: Duplicate;
  /** Si quedan otros por subir, se puede contestar lo mismo para todos. */
  more: boolean;
  decide: (decision: Decision, forAll: boolean) => void;
};

export function useDocuments(companyId: string) {
  const [documents, setDocuments] = useState<CompanyDocument[]>();
  const [loadError, setLoadError] = useState<string>();
  const [uploading, setUploading] = useState<string>();
  const [rejected, setRejected] = useState<Rejection[]>([]);
  const [question, setQuestion] = useState<DuplicateQuestion>();
  const nextQuestion = useRef(0);

  const refresh = useCallback(
    () =>
      listDocuments(companyId).then(
        (found) => {
          setLoadError(undefined);
          setDocuments(found);
        },
        (cause) => setLoadError(errorMessage(cause)),
      ),
    [companyId],
  );

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Mientras haya algo sin terminar, consulta el estado cada pocos segundos.
  const waiting = documents?.some(
    ({ status, dates_status, replacement }) =>
      status === "pending" ||
      status === "processing" ||
      (status === "ready" && dates_status === "searching") ||
      (replacement && replacement.status !== "failed"),
  );
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(refresh, POLL_MS);
    return () => clearInterval(timer);
  }, [waiting, refresh]);

  const put = (document: CompanyDocument) =>
    setDocuments((all = []) =>
      all.some(({ id }) => id === document.id)
        ? all.map((other) => (other.id === document.id ? document : other))
        : [document, ...all],
    );

  const ask = (duplicate: Duplicate, more: boolean) =>
    new Promise<{ decision: Decision; forAll: boolean }>((resolve) =>
      setQuestion({
        key: nextQuestion.current++,
        duplicate,
        more,
        decide: (decision, forAll) => {
          setQuestion(undefined);
          resolve({ decision, forAll });
        },
      }),
    );

  /**
   * Devuelve los identificadores de los que se subieron. Sin carpeta, los ve toda la empresa.
   * Si ya hay uno con ese nombre, espera a que la persona elija.
   */
  async function upload(files: File[], folderId?: string): Promise<string[]> {
    if (uploading || files.length === 0) return [];
    const uploaded: string[] = [];
    let always: Decision | undefined;
    const reject = (name: string, reason: string) =>
      setRejected((all) => [...all, { name, reason }]);
    setRejected([]);
    for (const [index, file] of files.entries()) {
      if (file.size > MAX_BYTES) {
        reject(file.name, TOO_LARGE);
        continue;
      }
      setUploading(file.name);
      try {
        const document = await uploadDocument(companyId, file, { folderId }).catch(async (cause) => {
          // Uno idéntico no se sube de ninguna manera.
          if (!(cause instanceof DuplicateError) || cause.duplicate.same_content) throw cause;
          const { duplicate } = cause;
          let decision = always;
          if (!decision || (decision === "replace" && !duplicate.can_replace)) {
            const answer = await ask(duplicate, index < files.length - 1);
            decision = answer.decision;
            if (answer.forAll) always = decision;
          }
          if (decision === "cancel") return undefined;
          return uploadDocument(
            companyId,
            file,
            decision === "keep"
              ? { folderId, keepBoth: true }
              : { replaces: duplicate.document_id },
          );
        });
        if (!document) continue;
        uploaded.push(document.id);
        put(document);
      } catch (cause) {
        reject(file.name, errorMessage(cause));
      }
    }
    setUploading(undefined);
    return uploaded;
  }

  const clearRejected = () => setRejected([]);

  async function remove(id: string) {
    await deleteDocument(companyId, id);
    setDocuments((all) => all?.filter((document) => document.id !== id));
  }

  async function move(id: string, folderId: string | null) {
    put(await moveDocument(companyId, id, folderId));
  }

  /** La versión nueva se lee aparte: hasta que esté lista, sigue valiendo la anterior. */
  async function replace(id: string, file: File) {
    if (file.size > MAX_BYTES) throw new ApiError(TOO_LARGE);
    setUploading(file.name);
    try {
      put(await uploadDocument(companyId, file, { replaces: id }));
    } finally {
      setUploading(undefined);
    }
  }

  async function dismissReplacement(id: string) {
    await discardReplacement(companyId, id);
    setDocuments((all) =>
      all?.map((document) => (document.id === id ? { ...document, replacement: null } : document)),
    );
  }

  async function findDates(id: string) {
    await searchDates(companyId, id);
    await refresh();
  }

  /** El de hoy, aunque el identificador sea de una versión que se reemplazó. */
  const find = (wanted: string) =>
    documents?.find(({ id, previous_ids }) => id === wanted || previous_ids.includes(wanted));

  return {
    documents,
    question,
    find,
    replace,
    dismissReplacement,
    findDates,
    loadError,
    uploading,
    rejected,
    refresh,
    upload,
    move,
    remove,
    clearRejected,
  };
}

export type DocumentsState = ReturnType<typeof useDocuments>;
