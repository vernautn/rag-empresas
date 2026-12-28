"use client";

import { useEffect, useState } from "react";
import { waitForServer } from "@/lib/api";
import { authMessage } from "@/lib/auth-errors";
import { DEMO_QUESTIONS } from "@/lib/demo";
import { supabase } from "@/lib/supabase";

/** Entra con un usuario anónimo: cada visitante tiene sus propios chats. */
export function DemoCard() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  // Mientras la persona lee, el servidor ya se va prendiendo.
  useEffect(() => void waitForServer(), []);

  async function enter() {
    setBusy(true);
    setError(undefined);
    const { error: failure } = await supabase.auth.signInAnonymously();
    if (!failure) return; // La app cambia sola de pantalla.
    setError(authMessage(failure.code));
    setBusy(false);
  }

  return (
    <section aria-labelledby="demo" className="card p-6 sm:p-8">
      <h2 id="demo" className="text-2xl font-bold">
        Probá la demo
      </h2>
      <p className="mt-2 text-faded">
        Entrás a una empresa inventada, con sus documentos ya cargados. No hace falta crear una
        cuenta.
      </p>
      {error && (
        <p role="alert" className="mt-4 text-fault">
          {error}
        </p>
      )}
      <button type="button" disabled={busy} onClick={enter} className="button mt-5 w-full">
        {busy ? "Entrando…" : "Probar la demo"}
      </button>
    </section>
  );
}

/** Para empezar sin tener que adivinar qué hay en los documentos. */
export function DemoStart({ onAsk }: { onAsk: (question: string) => void }) {
  return (
    <div className="mt-6 animate-appear">
      <ul aria-label="Preguntas de ejemplo" className="flex flex-wrap justify-center gap-2">
        {DEMO_QUESTIONS.map((question) => (
          <li key={question}>
            <button
              type="button"
              onClick={() => onAsk(question)}
              className="rounded-card bg-sheet/80 px-4 py-2 text-left text-[0.9375rem] transition-colors hover:bg-sheet"
            >
              {question}
            </button>
          </li>
        ))}
      </ul>
      <p className="mt-5 text-center text-sm text-balance text-ink/80">
        Es una demo con datos inventados. No escribas datos personales: la IA que usa es la gratuita
        de Google, que puede guardar lo que preguntes.
      </p>
    </div>
  );
}
