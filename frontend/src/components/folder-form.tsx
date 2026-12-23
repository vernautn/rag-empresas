"use client";

import { type FormEvent, useEffect, useState } from "react";
import { errorMessage, type Folder, type FolderData, listPeople, type People } from "@/lib/api";
import { ConfirmButton } from "./confirm-button";

type Props = {
  companyId: string;
  /** Sin esto, es una carpeta nueva. */
  folder?: Folder;
  onSave: (data: FolderData) => Promise<void>;
  onRemove: () => Promise<void>;
  onClose: () => void;
};

const OPTION = "flex cursor-pointer items-start gap-3 py-1.5";
const MARK = "mt-1 size-4 shrink-0 accent-pen";

export function FolderForm({ companyId, folder, onSave, onRemove, onClose }: Props) {
  const [name, setName] = useState(folder?.name ?? "");
  const [restricted, setRestricted] = useState(folder?.restricted ?? false);
  const [userIds, setUserIds] = useState(folder?.user_ids ?? []);
  const [members, setMembers] = useState<People["members"]>();
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    listPeople(companyId).then(
      (people) => setMembers(people.members.filter(({ role }) => role === "member")),
      (cause) => setError(errorMessage(cause)),
    );
  }, [companyId]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) {
      setError("Escribí el nombre de la carpeta.");
      return;
    }
    setBusy(true);
    setError(undefined);
    try {
      await onSave({ name: name.trim(), restricted, user_ids: restricted ? userIds : [] });
    } catch (cause) {
      setError(errorMessage(cause));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="card mt-4 animate-rise p-5 sm:p-6">
      <h2 className="text-lg font-bold">{folder ? "Editar carpeta" : "Nueva carpeta"}</h2>
      <label htmlFor="folder-name" className="mt-4 block font-semibold">
        Nombre
      </label>
      <input
        id="folder-name"
        autoFocus
        required
        maxLength={80}
        autoComplete="off"
        value={name}
        onChange={(event) => setName(event.target.value)}
        className="field mt-1.5"
      />

      <fieldset className="mt-5">
        <legend className="mb-1 font-semibold">Quién la ve</legend>
        <label className={OPTION}>
          <input
            type="radio"
            name="access"
            checked={!restricted}
            onChange={() => setRestricted(false)}
            className={MARK}
          />
          Toda la empresa
        </label>
        <label className={OPTION}>
          <input
            type="radio"
            name="access"
            checked={restricted}
            onChange={() => setRestricted(true)}
            className={MARK}
          />
          Solo quienes administran la empresa y las personas que elijas
        </label>
      </fieldset>

      {restricted && members && (
        <fieldset className="mt-3 animate-appear rounded-control bg-page px-4 py-3">
          <legend className="sr-only">Personas elegidas</legend>
          {members.length === 0 && (
            <p className="text-faded">
              Por ahora no hay otras personas en la empresa, así que la ven solo quienes administran.
            </p>
          )}
          {members.map(({ user_id, email }) => (
            <label key={user_id} className={OPTION}>
              <input
                type="checkbox"
                checked={userIds.includes(user_id)}
                onChange={(event) =>
                  setUserIds((all) =>
                    event.target.checked
                      ? [...all, user_id]
                      : all.filter((other) => other !== user_id),
                  )
                }
                className={MARK}
              />
              <span className="min-w-0 break-words">{email}</span>
            </label>
          ))}
        </fieldset>
      )}

      {error && (
        <p role="alert" className="mt-4 text-fault">
          {error}
        </p>
      )}
      <div className="mt-6 flex flex-wrap items-center gap-3">
        <button type="submit" disabled={busy} className="button">
          {busy ? "Guardando…" : folder ? "Guardar" : "Crear carpeta"}
        </button>
        <button type="button" onClick={onClose} className="button-quiet">
          Cancelar
        </button>
        {folder && (
          <div className="ml-auto">
            <ConfirmButton
              action="Borrar"
              subject={`la carpeta ${folder.name}`}
              onConfirm={onRemove}
            />
          </div>
        )}
      </div>
    </form>
  );
}
