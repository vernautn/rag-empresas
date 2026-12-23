"use client";

import { type FormEvent, useCallback, useEffect, useState } from "react";
import {
  cancelInvitation,
  errorMessage,
  invitePerson,
  listPeople,
  type People as PeopleData,
  removeMember,
} from "@/lib/api";
import { ConfirmButton } from "./confirm-button";

export function People({ companyId, userId }: { companyId: string; userId: string }) {
  const [people, setPeople] = useState<PeopleData>();
  const [loadError, setLoadError] = useState<string>();
  const [inviteError, setInviteError] = useState<string>();
  const [invited, setInvited] = useState<string>();
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(
    () =>
      listPeople(companyId).then(
        (found) => {
          setLoadError(undefined);
          setPeople(found);
        },
        (cause) => setLoadError(errorMessage(cause)),
      ),
    [companyId],
  );
  useEffect(() => {
    void refresh();
  }, [refresh]);

  const isAdmin = people?.members.some(
    ({ user_id, role }) => user_id === userId && role === "admin",
  );

  async function invite(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const email = String(new FormData(form).get("email")).trim();
    setBusy(true);
    setInviteError(undefined);
    setInvited(undefined);
    try {
      setInvited((await invitePerson(companyId, email)).email);
      form.reset();
      await refresh();
    } catch (cause) {
      setInviteError(errorMessage(cause));
    }
    setBusy(false);
  }

  return (
    <div className="flex-1 overflow-y-auto px-4">
      <div className="mx-auto max-w-2xl animate-rise py-10">
        <h1 className="text-4xl font-bold">Personas</h1>
        <p className="mt-3 text-faded">
          Quienes están en la empresa pueden ver los documentos, subir otros y hacer preguntas.
        </p>
        {loadError && (
          <p role="alert" className="mt-4 text-fault">
            {loadError}{" "}
            <button type="button" onClick={refresh} className="link">
              Reintentar
            </button>
          </p>
        )}

        {isAdmin && (
          <form onSubmit={invite} className="card mt-8 p-5 sm:p-6">
            <label htmlFor="invite-email" className="block font-semibold">
              Correo de la persona que querés invitar
            </label>
            <div className="mt-2 flex flex-wrap gap-2">
              <input
                id="invite-email"
                name="email"
                type="email"
                required
                autoComplete="off"
                className="field min-w-0 flex-1 basis-48"
              />
              <button type="submit" disabled={busy} className="button">
                Invitar
              </button>
            </div>
            <div aria-live="polite" className="text-sm [&>p]:mt-3">
              {inviteError && <p className="text-fault">{inviteError}</p>}
              {invited && (
                <p>
                  Listo. Avisale a {invited} que cree su cuenta o ingrese con ese correo: va a ver la
                  invitación al entrar.
                </p>
              )}
            </div>
          </form>
        )}

        <ul className="card mt-5 divide-y divide-edge px-5 empty:hidden">
          {people?.members.map(({ user_id, email, role }) => (
            <li key={user_id} className="flex items-center gap-4 py-4">
              <div className="min-w-0 flex-1">
                <p className="truncate font-semibold">{email}</p>
                <p className="text-sm text-faded">
                  {role === "admin" ? "Administra la empresa" : "Miembro"}
                </p>
              </div>
              {isAdmin && role === "member" && (
                <ConfirmButton
                  action="Quitar"
                  subject={email}
                  onConfirm={async () => {
                    await removeMember(companyId, user_id);
                    await refresh();
                  }}
                />
              )}
            </li>
          ))}
          {people?.invitations.map(({ id, email }) => (
            <li key={id} className="flex items-center gap-4 py-4">
              <div className="min-w-0 flex-1">
                <p className="truncate font-semibold">{email}</p>
                <p className="text-sm text-faded">Todavía no aceptó la invitación</p>
              </div>
              <ConfirmButton
                action="Cancelar"
                subject={`la invitación de ${email}`}
                onConfirm={async () => {
                  await cancelInvitation(companyId, id);
                  await refresh();
                }}
              />
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
