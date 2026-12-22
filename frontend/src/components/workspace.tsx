"use client";

import { type DragEvent, useRef, useState } from "react";
import { type Answer, askQuestion, type Company, errorMessage, type Source } from "@/lib/api";
import { useDocuments } from "@/lib/use-documents";
import type { User } from "./app";
import { Chat } from "./chat";
import { Documents } from "./documents";
import { Icon } from "./icons";
import { People } from "./people";
import { Sidebar } from "./sidebar";
import { SourcePanel } from "./source-panel";

export type View = "chat" | "documents" | "people";
export type Exchange = { id: number; question: string; answer?: Answer; error?: string };
export type Conversation = { id: number; exchanges: Exchange[] };

type Props = {
  company: Company;
  companies: Company[];
  user: User;
  onSelectCompany: (id: string) => void;
};

const isWide = () => window.matchMedia("(min-width: 64rem)").matches;

export function Workspace({ company, companies, user, onSelectCompany }: Props) {
  const store = useDocuments(company.id);
  const [view, setView] = useState<View>("chat");
  const [sidebarOpen, setSidebarOpen] = useState(isWide);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<number>();
  const [attachedIds, setAttachedIds] = useState<string[]>([]);
  const [source, setSource] = useState<Source>();
  const [dragging, setDragging] = useState(false);
  const nextId = useRef(0);

  function clearAttachments() {
    setAttachedIds([]);
    store.clearRejected();
  }

  function open(next: View, conversationId?: number) {
    setView(next);
    setActiveId(conversationId);
    clearAttachments();
    setSource(undefined);
    if (!isWide()) setSidebarOpen(false);
  }

  async function upload(files: File[]) {
    const ids = await store.upload(files);
    setAttachedIds((all) => [...all, ...ids]);
  }

  async function ask(question: string) {
    const exchangeId = nextId.current++;
    const conversationId = activeId ?? nextId.current++;
    const change = (update: (exchanges: Exchange[]) => Exchange[]) =>
      setConversations((all) =>
        all.map((item) =>
          item.id === conversationId ? { ...item, exchanges: update(item.exchanges) } : item,
        ),
      );

    const exchange = { id: exchangeId, question };
    if (activeId === undefined) {
      setConversations((all) => [{ id: conversationId, exchanges: [exchange] }, ...all]);
      setActiveId(conversationId);
    } else {
      change((exchanges) => [...exchanges, exchange]);
    }
    clearAttachments();

    let result: Partial<Exchange>;
    try {
      result = { answer: await askQuestion(company.id, question) };
    } catch (cause) {
      result = { error: errorMessage(cause) };
    }
    change((exchanges) =>
      exchanges.map((item) => (item.id === exchangeId ? { ...item, ...result } : item)),
    );
  }

  function drop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    void upload([...event.dataTransfer.files]);
  }

  return (
    <div className="flex h-dvh">
      {sidebarOpen && (
        <>
          <button
            type="button"
            aria-label="Cerrar barra lateral"
            onClick={() => setSidebarOpen(false)}
            className="fixed inset-0 z-10 bg-ink/30 lg:hidden"
          />
          <Sidebar
            company={company}
            companies={companies}
            email={user.email}
            view={view}
            conversations={conversations}
            activeId={activeId}
            onNewChat={() => open("chat")}
            onOpenChat={(id) => open("chat", id)}
            onOpenView={open}
            onSelectCompany={onSelectCompany}
            onClose={() => setSidebarOpen(false)}
          />
        </>
      )}

      <main
        onDragOver={(event) => {
          if (!event.dataTransfer.types.includes("Files")) return;
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);
        }}
        onDrop={drop}
        className="relative flex min-w-0 flex-1 flex-col"
      >
        {!sidebarOpen && (
          <div className="flex gap-1 p-2">
            <button
              type="button"
              aria-label="Mostrar barra lateral"
              title="Mostrar barra lateral"
              onClick={() => setSidebarOpen(true)}
              className="icon-button"
            >
              <Icon name="sidebar" />
            </button>
            <button
              type="button"
              aria-label="Nuevo chat"
              title="Nuevo chat"
              onClick={() => open("chat")}
              className="icon-button"
            >
              <Icon name="plus" />
            </button>
          </div>
        )}
        {view === "chat" && (
          <Chat
            key={activeId ?? "new"}
            conversation={conversations.find(({ id }) => id === activeId)}
            store={store}
            attachedIds={attachedIds}
            selected={source}
            onFiles={upload}
            onAsk={ask}
            onSelectSource={setSource}
          />
        )}
        {view === "documents" && <Documents store={store} onFiles={upload} />}
        {view === "people" && <People companyId={company.id} userId={user.id} />}
        {dragging && (
          <div className="pointer-events-none absolute inset-3 grid place-items-center rounded-2xl border-2 border-dashed border-pen bg-page/90 text-lg font-medium">
            Soltá los archivos para subirlos
          </div>
        )}
      </main>

      {source && <SourcePanel source={source} onClose={() => setSource(undefined)} />}
    </div>
  );
}
