"use client";

import { type FormEvent, useState } from "react";
import { authMessage } from "@/lib/auth-errors";
import { DEMO, SIGNUP } from "@/lib/demo";
import { newPasswordRules, PASSWORD_HELP } from "@/lib/password";
import { supabase } from "@/lib/supabase";
import { DemoCard } from "./demo";
import { Logo } from "./logo";

type Mode = "login" | "signup" | "forgot";

const TABS = [
  { mode: "login", label: "Ingresar" },
  { mode: "signup", label: "Crear cuenta" },
] as const;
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
    <main className="grid min-h-dvh content-start gap-8 p-4 sm:p-6 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)] lg:content-stretch lg:p-5">
      <section className="flex flex-col lg:sky lg:relative lg:isolate lg:overflow-hidden lg:rounded-[28px] lg:p-10 xl:p-14">
        <Logo onColor />
        <h1 className="mt-8 max-w-xl text-3xl font-bold sm:text-4xl lg:mt-14 lg:text-5xl lg:leading-[1.08] xl:text-6xl">
          Preguntale a los documentos de tu empresa
        </h1>
        <Example />
      </section>
      <div className="mx-auto grid w-full max-w-md gap-4 self-start lg:self-center">
        {DEMO && <DemoCard />}
        <section className="card p-6 sm:p-8">
          {SIGNUP && (
            <div
              role="group"
              aria-label="Ingresar o crear una cuenta"
              className="mb-7 grid grid-cols-2 gap-1 rounded-full bg-page p-1"
            >
              {TABS.map((tab) => (
                <button
                  key={tab.mode}
                  type="button"
                  aria-pressed={mode === tab.mode}
                  onClick={() => switchTo(tab.mode)}
                  className="min-h-10 rounded-full font-semibold text-faded transition-colors hover:text-ink aria-pressed:bg-sheet aria-pressed:text-ink aria-pressed:shadow-sm"
                >
                  {tab.label}
                </button>
              ))}
            </div>
          )}
          {sentTo ? (
            <div role="status" className="animate-rise">
              <h2 className="text-2xl font-bold">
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
              <h2 className="text-2xl font-bold">{TITLE[mode]}</h2>
              {mode === "forgot" && (
                <p className="mt-2 text-faded">
                  Te mandamos un enlace por correo para elegir una nueva.
                </p>
              )}
              <label className="mt-6 block font-semibold" htmlFor="email">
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
                  <label className="mt-4 block font-semibold" htmlFor="password">
                    Contraseña
                  </label>
                  <input
                    id="password"
                    name="password"
                    type="password"
                    required
                    {...(mode === "signup" && newPasswordRules)}
                    autoComplete={mode === "signup" ? "new-password" : "current-password"}
                    aria-describedby={mode === "signup" ? "password-help" : undefined}
                    className="field mt-1.5"
                  />
                </>
              )}
              {mode === "signup" && (
                <p id="password-help" className="mt-1.5 text-sm text-faded">
                  {PASSWORD_HELP}
                </p>
              )}
              {error && (
                <p role="alert" className="mt-4 text-fault">
                  {error}
                </p>
              )}
              <button type="submit" disabled={busy} className={`${DEMO ? "button-quiet" : "button"} mt-6 w-full`}>
                {busy ? "Un momento…" : SUBMIT[mode]}
              </button>
            </form>
          )}
          {mode === "login" && (
            <button type="button" onClick={() => switchTo("forgot")} className="link mt-5">
              Olvidé mi contraseña
            </button>
          )}
          {mode === "forgot" && (
            <button type="button" onClick={() => switchTo("login")} className="link mt-5">
              Volver a ingresar
            </button>
          )}
        </section>
      </div>
    </main>
  );
}

/** Muestra cómo se usa, con datos inventados. En pantallas chicas no entra. */
function Example() {
  return (
    <div
      role="img"
      aria-label="Ejemplo: alguien pregunta cuándo vence el alquiler del depósito. La respuesta da la fecha y muestra el contrato y la página de donde salió."
      className="mt-auto hidden pt-12 lg:block"
    >
      <span className="absolute right-[6%] -bottom-24 -z-10 size-[clamp(18rem,34vw,30rem)] animate-light rounded-full bg-white/45" />
      <div aria-hidden="true" className="ml-auto flex max-w-md flex-col gap-3 text-[1.0625rem]">
        <p className="max-w-[85%] self-end rounded-card rounded-br-tail bg-ink px-5 py-3 text-white">
          ¿Cuándo vence el alquiler del depósito?
        </p>
        <div className="card rounded-bl-tail px-5 py-4 shadow-float">
          <p>El 28 de febrero de 2028. El contrato dura 24 meses desde el 1 de marzo de 2026.</p>
          <p className="mt-3 w-fit rounded-full bg-marker px-3.5 py-1.5 text-sm font-medium">
            Contrato de alquiler.pdf <span className="text-faded">pág. 2</span>
          </p>
        </div>
      </div>
    </div>
  );
}
