"use client";

import { useState } from "react";
import {
  acceptInvitation,
  declineInvitation,
  errorMessage,
  type ReceivedInvitation,
} from "@/lib/api";
import { SignOutButton } from "./app";

type Props = {
  invitation: ReceivedInvitation;
  /** Recibe la empresa a la que se sumó, si aceptó. */
  onAnswered: (companyId?: string) => void;
};

export function Invitation({ invitation, onAnswered }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  async function answer(accept: boolean) {
    setBusy(true);
    setError(undefined);
    try {
      if (accept) {
        onAnswered((await acceptInvitation(invitation.id)).id);
      } else {
        await declineInvitation(invitation.id);
        onAnswered();
      }
    } catch (cause) {
      setError(errorMessage(cause));
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto max-w-md px-6 pt-[24vh]">
      <h1 className="text-3xl font-semibold text-balance break-words">
        Te invitaron a {invitation.company_name}
      </h1>
      <p className="mt-4 text-faded">
        Si aceptás, vas a poder ver sus documentos y hacer preguntas. Las personas de la empresa van a
        ver tu correo.
      </p>
      {error && (
        <p role="alert" className="mt-4 text-fault">
          {error}
        </p>
      )}
      <div className="mt-7 flex flex-wrap items-center gap-5">
        <button type="button" disabled={busy} onClick={() => answer(true)} className="button">
          Aceptar
        </button>
        <button type="button" disabled={busy} onClick={() => answer(false)} className="link">
          Rechazar
        </button>
        <SignOutButton />
      </div>
    </main>
  );
}
