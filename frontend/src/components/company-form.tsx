"use client";

import { type FormEvent, useState } from "react";
import { type Company, createCompany, errorMessage } from "@/lib/api";
import { SignOutButton } from "./app";

export function CompanyForm({ onCreated }: { onCreated: (company: Company) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = String(new FormData(event.currentTarget).get("name")).trim();
    if (!name) {
      setError("Escribí el nombre de la empresa.");
      return;
    }
    setBusy(true);
    setError(undefined);
    try {
      onCreated(await createCompany(name));
    } catch (cause) {
      setError(errorMessage(cause));
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto max-w-md px-6 pt-[22vh]">
      <h1 className="headline text-4xl">¿De qué empresa son los documentos?</h1>
      <form onSubmit={submit} className="mt-8">
        <label className="block font-medium" htmlFor="name">
          Nombre de la empresa
        </label>
        <input
          id="name"
          name="name"
          required
          maxLength={120}
          autoComplete="organization"
          className="field mt-1.5"
        />
        {error && (
          <p role="alert" className="mt-4 text-fault">
            {error}
          </p>
        )}
        <div className="mt-6 flex items-center gap-5">
          <button type="submit" disabled={busy} className="button">
            {busy ? "Creando…" : "Crear empresa"}
          </button>
          <SignOutButton />
        </div>
      </form>
    </main>
  );
}
