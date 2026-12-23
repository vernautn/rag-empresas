"use client";

import { type FormEvent, useState } from "react";
import { authMessage } from "@/lib/auth-errors";
import { supabase } from "@/lib/supabase";

/** Se muestra al volver desde el enlace de recuperación, que ya deja la sesión iniciada. */
export function NewPasswordForm({ email, onDone }: { email: string; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const password = String(new FormData(event.currentTarget).get("password"));
    setBusy(true);
    setError(undefined);
    const { error: failure } = await supabase.auth.updateUser({ password });
    if (failure) {
      setError(authMessage(failure.code));
      setBusy(false);
      return;
    }
    // Si alguien más había entrado con la contraseña vieja, queda afuera.
    await supabase.auth.signOut({ scope: "others" });
    onDone();
  }

  return (
    <main className="mx-auto max-w-sm animate-rise px-6 pt-[22vh]">
      <h1 className="text-2xl font-semibold">Elegí una contraseña nueva</h1>
      <p className="mt-3 break-words text-faded">Para la cuenta {email}</p>
      <form onSubmit={submit} className="mt-7">
        {/* Para que el navegador guarde la contraseña en la cuenta correcta. */}
        <input type="email" autoComplete="username" value={email} readOnly hidden />
        <label className="block font-medium" htmlFor="password">
          Contraseña nueva
        </label>
        <input
          id="password"
          name="password"
          type="password"
          required
          autoFocus
          minLength={8}
          autoComplete="new-password"
          aria-describedby="password-help"
          className="field mt-1.5"
        />
        <p id="password-help" className="mt-1.5 text-sm text-faded">
          Al menos 8 caracteres.
        </p>
        {error && (
          <p role="alert" className="mt-4 text-fault">
            {error}
          </p>
        )}
        <button type="submit" disabled={busy} className="button mt-6 w-full">
          {busy ? "Un momento…" : "Guardar contraseña"}
        </button>
      </form>
    </main>
  );
}
