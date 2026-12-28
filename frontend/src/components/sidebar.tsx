"use client";

import type { Company } from "@/lib/api";
import type { useConversations } from "@/lib/use-conversations";
import { SignOutButton } from "./app";
import { ChatList } from "./chat-list";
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
  /** Cuántos vencimientos avisan y todavía no vio. */
  alerts: number;
  onNewChat: () => void;
  onOpenChat: (key: string) => void;
  onRemoveChat: (key: string) => Promise<void>;
  onOpenView: (view: View) => void;
  onSelectCompany: (id: string) => void;
  onClose: () => void;
};

const ITEM =
  "flex min-h-11 w-full items-center gap-3 rounded-control px-3 text-left font-semibold text-faded transition-colors hover:bg-page hover:text-ink aria-[current]:bg-soft aria-[current]:text-ink";

export function Alerts({ count }: { count: number }) {
  if (count === 0) return null;
  return (
    <span className="ml-auto rounded-full bg-pen px-2 py-0.5 text-xs font-bold text-white tabular-nums">
      {count}
      <span className="sr-only">{count === 1 ? " aviso" : " avisos"}</span>
    </span>
  );
}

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
          aria-current={view === "dates" ? "page" : undefined}
          onClick={() => props.onOpenView("dates")}
          className={ITEM}
        >
          <Icon name="bell" />
          Vencimientos
          <Alerts count={props.alerts} />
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
            <button
              type="button"
              aria-current={view === "brand" ? "page" : undefined}
              onClick={() => props.onOpenView("brand")}
              className={ITEM}
            >
              <Icon name="image" />
              Imagen de la empresa
            </button>
          </>
        )}
      </nav>

      <ChatList
        companyId={company.id}
        chats={chats}
        currentKey={view === "chat" ? activeKey : undefined}
        onOpen={props.onOpenChat}
        onRemove={props.onRemoveChat}
      />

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
          {email || "Visitante de la demo"}
        </p>
        <div className="mt-2 text-sm">
          <SignOutButton label={email ? undefined : "Salir de la demo"} />
        </div>
      </div>
    </aside>
  );
}
