"use client";

import type { Company } from "@/lib/api";
import { isAnswering, type useConversations } from "@/lib/use-conversations";
import { SignOutButton } from "./app";
import { ConfirmButton } from "./confirm-button";
import { Icon } from "./icons";
import { Logo } from "./logo";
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
  "flex min-h-11 w-full items-center gap-3 rounded-control px-3 text-left font-semibold text-faded transition-colors hover:bg-page hover:text-ink aria-[current]:bg-soft aria-[current]:text-ink";

export function Sidebar(props: Props) {
  const { company, companies, email, view, chats, activeKey } = props;
  return (
    <aside className="flex h-full w-72 flex-col border-r border-edge bg-sheet text-[0.9375rem]">
      <div className="flex items-center justify-between pt-4 pr-3 pb-5 pl-5">
        <Logo />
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

      <nav aria-label="Secciones" className="space-y-1 px-3">
        <button
          type="button"
          onClick={props.onNewChat}
          className="button mb-3 flex w-full items-center justify-center gap-2 pl-4"
        >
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
        {company.is_admin && (
          <>
            <button
              type="button"
              aria-current={view === "activity" ? "page" : undefined}
              onClick={() => props.onOpenView("activity")}
              className={ITEM}
            >
              <Icon name="activity" />
              Actividad
            </button>
            <button
              type="button"
              aria-current={view === "usage" ? "page" : undefined}
              onClick={() => props.onOpenView("usage")}
              className={ITEM}
            >
              <Icon name="usage" />
              Uso
            </button>
          </>
        )}
      </nav>

      <div className="mt-6 min-h-0 flex-1 overflow-y-auto px-3 pb-3">
        {chats.listError && (
          <p role="alert" className="px-3 text-sm text-fault">
            {chats.listError}{" "}
            <button type="button" onClick={chats.refresh} className="link">
              Reintentar
            </button>
          </p>
        )}
        {chats.conversations.length > 0 && (
          <>
            <h2 className="px-3 pb-1.5 text-sm font-semibold tracking-normal">Chats</h2>
            <ul>
              {chats.conversations.map((chat) => {
                const current = view === "chat" && chat.key === activeKey;
                return (
                  <li
                    key={chat.key}
                    className={`group flex animate-appear items-center rounded-control pr-1 transition-colors ${current ? "bg-soft" : "text-faded hover:bg-page hover:text-ink"}`}
                  >
                    <button
                      type="button"
                      aria-current={current ? "page" : undefined}
                      title={chat.title}
                      onClick={() => props.onOpenChat(chat.key)}
                      className="min-w-0 flex-1 truncate rounded-control px-3 py-2 text-left"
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

      <div className="border-t border-edge px-5 py-4">
        {companies.length > 1 ? (
          <select
            aria-label="Empresa"
            value={company.id}
            onChange={(event) => props.onSelectCompany(event.target.value)}
            className="-ml-1 w-full truncate rounded bg-transparent font-bold"
          >
            {companies.map(({ id, name }) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
        ) : (
          <p className="truncate font-bold">{company.name}</p>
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
