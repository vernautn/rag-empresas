import { useCallback, useEffect, useState } from "react";
import {
  type CompanyDocument,
  deleteDocument,
  errorMessage,
  listDocuments,
  moveDocument,
  uploadDocument,
} from "./api";

const MAX_BYTES = 20 * 1024 * 1024;
const POLL_MS = 3000;

export const STATUS = {
  pending: "En espera",
  processing: "Leyendo…",
  ready: "Listo",
  failed: "No se pudo leer",
};

export type Rejection = { name: string; reason: string };

export function useDocuments(companyId: string) {
  const [documents, setDocuments] = useState<CompanyDocument[]>();
  const [loadError, setLoadError] = useState<string>();
  const [uploading, setUploading] = useState<string>();
  const [rejected, setRejected] = useState<Rejection[]>([]);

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
  const waiting = documents?.some(({ status }) => status === "pending" || status === "processing");
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(refresh, POLL_MS);
    return () => clearInterval(timer);
  }, [waiting, refresh]);

  /** Devuelve los identificadores de los que se subieron. Sin carpeta, los ve toda la empresa. */
  async function upload(files: File[], folderId?: string): Promise<string[]> {
    if (uploading || files.length === 0) return [];
    const uploaded: string[] = [];
    const reject = (name: string, reason: string) =>
      setRejected((all) => [...all, { name, reason }]);
    setRejected([]);
    for (const file of files) {
      if (file.size > MAX_BYTES) {
        reject(file.name, "Supera el máximo de 20 MB");
        continue;
      }
      setUploading(file.name);
      try {
        const document = await uploadDocument(companyId, file, folderId);
        uploaded.push(document.id);
        setDocuments((all) => [document, ...(all ?? []).filter(({ id }) => id !== document.id)]);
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
    const moved = await moveDocument(companyId, id, folderId);
    setDocuments((all) => all?.map((document) => (document.id === id ? moved : document)));
  }

  return {
    documents,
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
