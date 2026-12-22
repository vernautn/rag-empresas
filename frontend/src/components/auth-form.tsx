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
    <main className="grid min-h-dvh content-center gap-12 px-6 py-12 lg:grid-cols-[minmax(0,1fr)_24rem] lg:items-center lg:gap-20 lg:px-[8vw]">
      <section>
        <h1 className="headline max-w-[14ch] text-5xl lg:text-7xl">
          Preguntale a los papeles de tu empresa
        </h1>
        {/* Muestra cómo se ve una respuesta con su fuente. En el celular taparía el formulario. */}
        <figure className="mt-14 hidden max-w-lg rounded-sm bg-sheet p-6 shadow-[0_1px_0_var(--color-edge)] lg:block">
          <p className="font-semibold">¿Cuándo devuelven el depósito?</p>
          <p className="mt-2">A los 60 días de terminado el contrato.</p>
          <blockquote className="mt-5 border-t border-edge pt-5 leading-8">
            El depósito en garantía es de 2 meses de alquiler{" "}
            <mark className="marked">y se devuelve a los 60 días de finalizado el contrato.</mark>
          </blockquote>
          <figcaption className="mt-3 text-sm text-faded">
            Ejemplo: contrato de alquiler, página 2
          </figcaption>
        </figure>
      </section>

      <section className="w-full max-w-sm">
        {sentTo ? (
          <div role="status">
            <h2 className="headline text-3xl">Confirmá tu correo</h2>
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
            <h2 className="headline text-3xl">{signingUp ? "Creá tu cuenta" : "Ingresá"}</h2>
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
          className="mt-5 text-pen underline underline-offset-4"
        >
          {signingUp ? "Ya tengo cuenta" : "Crear una cuenta"}
        </button>
      </section>
    </main>
  );
}
