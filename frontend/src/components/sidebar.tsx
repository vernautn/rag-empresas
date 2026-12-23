"use client";

import type { Company } from "@/lib/api";
import { isAnswering, type useConversations } from "@/lib/use-conversations";
import { SignOutButton } from "./app";
import { ConfirmButton } from "./confirm-button";
import { Icon } from "./icons";
import type { View } from "./workspace";

type Props = {
  company: Company;
  companies: Company[];
  email: string;
  view: View;
  chats: ReturnType<typeof useConversations>;
  activeKey?: string;
  onNewChat: () => void;
  onOpenChat: (key: string) => void;
  onRemoveChat: (key: string) => Promise<void>;
  onOpenView: (view: View) => void;
  onSelectCompany: (id: string) => void;
  onClose: () => void;
};

const ITEM =
  "flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-left hover:bg-hover aria-[current]:bg-hover";

export function Sidebar(props: Props) {
  const { company, companies, email, view, chats, activeKey } = props;
  return (
    <aside className="fixed inset-y-0 left-0 z-20 flex w-72 flex-col border-r border-edge bg-side text-[0.9375rem] shadow-xl lg:static lg:shrink-0 lg:shadow-none">
      <div className="flex items-center justify-between py-3 pr-2 pl-4">
        <span className="text-lg font-semibold">RAG Empresas</span>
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
        {chats.listError && (
          <p role="alert" className="px-2.5 text-sm text-fault">
            {chats.listError}{" "}
            <button type="button" onClick={chats.refresh} className="link">
              Reintentar
            </button>
          </p>
        )}
        {chats.conversations.length > 0 && (
          <>
            <h2 className="px-2.5 pb-1 text-sm text-faded">Chats</h2>
            <ul>
              {chats.conversations.map((chat) => {
                const current = view === "chat" && chat.key === activeKey;
                return (
                  <li
                    key={chat.key}
                    className={`group flex items-center rounded-lg pr-1 hover:bg-hover ${current ? "bg-hover" : ""}`}
                  >
                    <button
                      type="button"
                      aria-current={current ? "page" : undefined}
                      title={chat.title}
                      onClick={() => props.onOpenChat(chat.key)}
                      className="min-w-0 flex-1 truncate rounded-lg px-2.5 py-2 text-left"
                    >
                      {chat.title}
                    </button>
                    {!isAnswering(chat) && (
                      <div
                        className={
                          current ? "" : "sr-only group-hover:not-sr-only focus-within:not-sr-only"
                        }
                      >
                        <ConfirmButton
                          action="Borrar"
                          subject={`el chat ${chat.title}`}
                          onConfirm={() => props.onRemoveChat(chat.key)}
                        />
                      </div>
                    )}
                  </li>
                );
              })}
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
