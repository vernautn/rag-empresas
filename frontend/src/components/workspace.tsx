"use client";

import { useState } from "react";
import type { Company, Source } from "@/lib/api";
import { SignOutButton } from "./app";
import { Chat } from "./chat";
import { Documents } from "./documents";
import { SourcePanel } from "./source-panel";

type Props = {
  company: Company;
  companies: Company[];
  email: string;
  onSelectCompany: (id: string) => void;
};

export function Workspace({ company, companies, email, onSelectCompany }: Props) {
  const [source, setSource] = useState<Source>();
  // Solo cambia algo en pantallas chicas: en las grandes se ven las dos partes.
  const [view, setView] = useState<"chat" | "documents">("chat");

  return (
    <div className="flex h-dvh flex-col">
      <header className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-edge px-5 py-3">
        {companies.length > 1 ? (
          <select
            aria-label="Empresa"
            value={company.id}
            onChange={(event) => onSelectCompany(event.target.value)}
            className="headline max-w-full rounded-sm bg-transparent text-xl"
          >
            {companies.map(({ id, name }) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
        ) : (
          <h1 className="headline min-w-0 truncate text-xl">{company.name}</h1>
        )}
        <div className="ml-auto flex items-center gap-4 text-sm">
          <span className="hidden text-faded sm:inline">{email}</span>
          <SignOutButton />
        </div>
      </header>

      <nav aria-label="Secciones" className="flex border-b border-edge lg:hidden">
        {(["chat", "documents"] as const).map((name) => (
          <button
            key={name}
            type="button"
            aria-pressed={view === name}
            onClick={() => setView(name)}
            className="flex-1 border-b-2 border-transparent py-3 font-medium text-faded aria-pressed:border-pen aria-pressed:text-ink"
          >
            {name === "chat" ? "Preguntas" : "Documentos"}
          </button>
        ))}
      </nav>

      <div className="flex min-h-0 flex-1">
        <aside
          className={`${view === "documents" ? "flex" : "hidden"} w-full flex-col lg:flex lg:w-80 lg:shrink-0 lg:border-r lg:border-edge`}
        >
          <Documents companyId={company.id} />
        </aside>
        <main className={`${view === "chat" ? "flex" : "hidden"} min-w-0 flex-1 flex-col lg:flex`}>
          <Chat companyId={company.id} selected={source} onSelectSource={setSource} />
        </main>
        {source && <SourcePanel source={source} onClose={() => setSource(undefined)} />}
      </div>
    </div>
  );
}
