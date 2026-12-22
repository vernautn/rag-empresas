"use client";

import type { Company } from "@/lib/api";
import { SignOutButton } from "./app";
import { Icon } from "./icons";
import type { Conversation, View } from "./workspace";

type Props = {
  company: Company;
  companies: Company[];
  email: string;
  view: View;
  conversations: Conversation[];
  activeId?: number;
  onNewChat: () => void;
  onOpenChat: (id: number) => void;
  onOpenView: (view: View) => void;
  onSelectCompany: (id: string) => void;
  onClose: () => void;
};

const ITEM =
  "flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-left hover:bg-hover aria-[current]:bg-hover";

export function Sidebar(props: Props) {
  const { company, companies, email, view, conversations, activeId } = props;
  return (
    <aside className="fixed inset-y-0 left-0 z-20 flex w-72 flex-col border-r border-edge bg-side text-[0.9375rem] shadow-xl lg:static lg:shrink-0 lg:shadow-none">
      <div className="flex items-center justify-between py-3 pr-2 pl-4">
        <span className="font-serif text-xl font-semibold">RAG Empresas</span>
        <button
          type="button"
          aria-label="Ocultar barra lateral"
          title="Ocultar barra lateral"
          onClick={props.onClose}
          className="icon-button"
        >
          <Icon name="sidebar" />
        </button>
      </div>

      <nav aria-label="Secciones" className="px-2">
        <button type="button" onClick={props.onNewChat} className={ITEM}>
          <Icon name="plus" />
          Nuevo chat
        </button>
        <button
          type="button"
          aria-current={view === "documents" ? "page" : undefined}
          onClick={() => props.onOpenView("documents")}
          className={ITEM}
        >
          <Icon name="file" />
          Documentos
        </button>
        <button
          type="button"
          aria-current={view === "people" ? "page" : undefined}
          onClick={() => props.onOpenView("people")}
          className={ITEM}
        >
          <Icon name="people" />
          Personas
        </button>
      </nav>

      <div className="mt-5 min-h-0 flex-1 overflow-y-auto px-2 pb-3">
        {conversations.length > 0 && (
          <>
            <h2 className="px-2.5 pb-1 text-sm text-faded">Chats de esta sesión</h2>
            <ul>
              {conversations.map(({ id, exchanges }) => (
                <li key={id}>
                  <button
                    type="button"
                    aria-current={view === "chat" && id === activeId ? "page" : undefined}
                    onClick={() => props.onOpenChat(id)}
                    className={ITEM}
                  >
                    <span className="truncate">{exchanges[0].question}</span>
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>

      <div className="border-t border-edge px-4 py-3">
        {companies.length > 1 ? (
          <select
            aria-label="Empresa"
            value={company.id}
            onChange={(event) => props.onSelectCompany(event.target.value)}
            className="-ml-1 w-full truncate rounded bg-transparent font-semibold"
          >
            {companies.map(({ id, name }) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
        ) : (
          <p className="truncate font-semibold">{company.name}</p>
        )}
        <p className="truncate text-sm text-faded" title={email}>
          {email}
        </p>
        <div className="mt-2 text-sm">
          <SignOutButton />
        </div>
      </div>
    </aside>
  );
}
