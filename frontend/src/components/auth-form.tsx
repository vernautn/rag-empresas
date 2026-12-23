"use client";

import { type FormEvent, useState } from "react";
import { supabase } from "@/lib/supabase";

const MESSAGES: Record<string, string> = {
  invalid_credentials: "El correo o la contraseña no coinciden.",
  email_not_confirmed: "Falta confirmar tu correo. Buscá el enlace que te mandamos.",
  user_already_exists: "Ya hay una cuenta con ese correo. Ingresá con tu contraseña.",
  email_exists: "Ya hay una cuenta con ese correo. Ingresá con tu contraseña.",
  weak_password: "Esa contraseña es muy débil. Probá con una más larga.",
  email_address_invalid: "Ese correo no es válido. Revisá que esté bien escrito.",
  signup_disabled: "El registro está cerrado por ahora.",
  over_email_send_rate_limit: "Se mandaron muchos correos seguidos. Probá de nuevo en una hora.",
  over_request_rate_limit: "Hubo muchos intentos seguidos. Esperá unos minutos.",
};

export function AuthForm() {
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [sentTo, setSentTo] = useState<string>();
  const signingUp = mode === "signup";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const credentials = {
      email: String(form.get("email")).trim(),
      password: String(form.get("password")),
    };
    setBusy(true);
    setError(undefined);
    try {
      const { data, error: failure } = signingUp
        ? await supabase.auth.signUp({
            ...credentials,
            options: { emailRedirectTo: window.location.origin },
          })
        : await supabase.auth.signInWithPassword(credentials);
      if (failure) {
        setError(
          MESSAGES[failure.code ?? ""] ?? "No se pudo completar. Revisá tu conexión y probá de nuevo.",
        );
      } else if (!data.session) {
        setSentTo(credentials.email);
      }
    } finally {
      setBusy(false);
    }
  }

  function switchMode() {
    setMode(signingUp ? "login" : "signup");
    setError(undefined);
    setSentTo(undefined);
  }

  return (
    <main className="mx-auto max-w-lg px-6 pt-[14vh] pb-12">
      <h1 className="text-center text-3xl font-semibold text-balance sm:text-4xl">
        Preguntale a los documentos de tu empresa
      </h1>
      <section className="mx-auto mt-10 max-w-sm rounded-2xl border border-edge bg-sheet p-6">
        {sentTo ? (
          <div role="status">
            <h2 className="text-xl font-semibold">Confirmá tu correo</h2>
            <p className="mt-4">
              Mandamos un enlace a <strong className="break-words">{sentTo}</strong>. Abrilo en este
              navegador para entrar.
            </p>
            <p className="mt-3 text-faded">
              Si no llega en unos minutos, revisá el correo no deseado. Si ya tenías cuenta, ingresá
              con tu contraseña.
            </p>
          </div>
        ) : (
          <form onSubmit={submit}>
            <h2 className="text-xl font-semibold">{signingUp ? "Creá tu cuenta" : "Ingresá"}</h2>
            <label className="mt-6 block font-medium" htmlFor="email">
              Correo
            </label>
            <input
              id="email"
              name="email"
              type="email"
              required
              autoComplete="email"
              className="field mt-1.5"
            />
            <label className="mt-4 block font-medium" htmlFor="password">
              Contraseña
            </label>
            <input
              id="password"
              name="password"
              type="password"
              required
              minLength={signingUp ? 8 : undefined}
              autoComplete={signingUp ? "new-password" : "current-password"}
              aria-describedby={signingUp ? "password-help" : undefined}
              className="field mt-1.5"
            />
            {signingUp && (
              <p id="password-help" className="mt-1.5 text-sm text-faded">
                Al menos 8 caracteres.
              </p>
            )}
            {error && (
              <p role="alert" className="mt-4 text-fault">
                {error}
              </p>
            )}
            <button type="submit" disabled={busy} className="button mt-6 w-full">
              {busy ? "Un momento…" : signingUp ? "Crear cuenta" : "Ingresar"}
            </button>
          </form>
        )}
        <button
          type="button"
          onClick={switchMode}
          className="link mt-5"
        >
          {signingUp ? "Ya tengo cuenta" : "Crear una cuenta"}
        </button>
      </section>
    </main>
  );
}
