import { useCallback, useEffect, useState } from "react";
import {
  deleteFolder,
  errorMessage,
  type Folder,
  type FolderData,
  listFolders,
  saveFolder,
} from "./api";

export function useFolders(companyId: string) {
  const [folders, setFolders] = useState<Folder[]>([]);
  const [error, setError] = useState<string>();

  const refresh = useCallback(
    () =>
      listFolders(companyId).then(
        (found) => {
          setError(undefined);
          setFolders(found);
        },
        (cause) => setError(errorMessage(cause)),
      ),
    [companyId],
  );
  useEffect(() => {
    void refresh();
  }, [refresh]);

  /** Crea una carpeta, o cambia la que se indique. */
  async function save(data: FolderData, id?: string): Promise<Folder> {
    const folder = await saveFolder(companyId, data, id);
    await refresh();
    return folder;
  }

  async function remove(id: string) {
    await deleteFolder(companyId, id);
    setFolders((all) => all.filter((folder) => folder.id !== id));
  }

  return { folders, error, refresh, save, remove };
}

export type FoldersState = ReturnType<typeof useFolders>;
