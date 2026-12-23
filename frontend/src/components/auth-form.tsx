"use client";

import { type FormEvent, useState } from "react";
import { authMessage } from "@/lib/auth-errors";
import { supabase } from "@/lib/supabase";

type Mode = "login" | "signup" | "forgot";

const TITLE = { login: "Ingresá", signup: "Creá tu cuenta", forgot: "Recuperá tu contraseña" };
const SUBMIT = { login: "Ingresar", signup: "Crear cuenta", forgot: "Mandar enlace" };

/** `linkError`: por qué falló el enlace del correo que trajo hasta acá. */
export function AuthForm({ linkError }: { linkError?: string }) {
  const [mode, setMode] = useState<Mode>("login");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(linkError);
  const [sentTo, setSentTo] = useState<string>();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const email = String(form.get("email")).trim();
    const password = String(form.get("password"));
    const backHere = window.location.origin;
    setBusy(true);
    setError(undefined);
    try {
      if (mode === "forgot") {
        const { error: failure } = await supabase.auth.resetPasswordForEmail(email, {
          redirectTo: backHere,
        });
        if (failure) setError(authMessage(failure.code));
        else setSentTo(email);
        return;
      }
      const { data, error: failure } =
        mode === "signup"
          ? await supabase.auth.signUp({ email, password, options: { emailRedirectTo: backHere } })
          : await supabase.auth.signInWithPassword({ email, password });
      if (failure) setError(authMessage(failure.code));
      else if (!data.session) setSentTo(email);
    } finally {
      setBusy(false);
    }
  }

  function switchTo(next: Mode) {
    setMode(next);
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
          <div role="status" className="animate-rise">
            <h2 className="text-xl font-semibold">
              {mode === "forgot" ? "Revisá tu correo" : "Confirmá tu correo"}
            </h2>
            <p className="mt-4">
              {mode === "forgot" ? (
                <>
                  Si hay una cuenta con <strong className="break-words">{sentTo}</strong>, le
                  mandamos un enlace para elegir una contraseña nueva.
                </>
              ) : (
                <>
                  Mandamos un enlace a <strong className="break-words">{sentTo}</strong>. Abrilo en
                  este navegador para entrar.
                </>
              )}
            </p>
            <p className="mt-3 text-faded">
              Si no llega en unos minutos, revisá el correo no deseado.
              {mode === "signup" && " Si ya tenías cuenta, ingresá con tu contraseña."}
            </p>
          </div>
        ) : (
          <form onSubmit={submit}>
            <h2 className="text-xl font-semibold">{TITLE[mode]}</h2>
            {mode === "forgot" && (
              <p className="mt-2 text-faded">
                Te mandamos un enlace por correo para elegir una nueva.
              </p>
            )}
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
            {mode !== "forgot" && (
              <>
                <label className="mt-4 block font-medium" htmlFor="password">
                  Contraseña
                </label>
                <input
                  id="password"
                  name="password"
                  type="password"
                  required
                  minLength={mode === "signup" ? 8 : undefined}
                  autoComplete={mode === "signup" ? "new-password" : "current-password"}
                  aria-describedby={mode === "signup" ? "password-help" : undefined}
                  className="field mt-1.5"
                />
              </>
            )}
            {mode === "signup" && (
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
              {busy ? "Un momento…" : SUBMIT[mode]}
            </button>
          </form>
        )}
        <div className="mt-5 flex flex-wrap justify-between gap-x-5 gap-y-2">
          {mode === "login" ? (
            <>
              <button type="button" onClick={() => switchTo("signup")} className="link">
                Crear una cuenta
              </button>
              <button type="button" onClick={() => switchTo("forgot")} className="link">
                Olvidé mi contraseña
              </button>
            </>
          ) : (
            <button type="button" onClick={() => switchTo("login")} className="link">
              {mode === "signup" ? "Ya tengo cuenta" : "Volver a ingresar"}
            </button>
          )}
        </div>
      </section>
    </main>
  );
}
