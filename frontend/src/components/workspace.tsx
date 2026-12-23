"use client";

import { type DragEvent, useState } from "react";
import { flushSync } from "react-dom";
import type { Company, GeneratedFile, Source } from "@/lib/api";
import { useConversations } from "@/lib/use-conversations";
import { useDocuments } from "@/lib/use-documents";
import type { User } from "./app";
import { Chat } from "./chat";
import { Documents } from "./documents";
import { FilePanel } from "./file-panel";
import { Icon } from "./icons";
import { People } from "./people";
import { Sidebar } from "./sidebar";
import { SourcePanel } from "./source-panel";

export type View = "chat" | "documents" | "people";

/** Lo que está abierto en el panel del costado. */
export type Shown = Source | GeneratedFile;

type Props = {
  company: Company;
  companies: Company[];
  user: User;
  onSelectCompany: (id: string) => void;
};

const isWide = () => window.matchMedia("(min-width: 64rem)").matches;

export function Workspace({ company, companies, user, onSelectCompany }: Props) {
  const store = useDocuments(company.id);
  const chats = useConversations(company.id);
  const [view, setView] = useState<View>("chat");
  const [sidebarOpen, setSidebarOpen] = useState(isWide);
  const [activeKey, setActiveKey] = useState<string>();
  const [attachedIds, setAttachedIds] = useState<string[]>([]);
  const [shown, setShown] = useState<Shown>();
  const [dragging, setDragging] = useState(false);

  function clearAttachments() {
    setAttachedIds([]);
    store.clearRejected();
  }

  function open(next: View, chatKey?: string) {
    setView(next);
    setActiveKey(chatKey);
    if (chatKey) void chats.load(chatKey);
    clearAttachments();
    setShown(undefined);
    if (!isWide()) setSidebarOpen(false);
  }

  async function upload(files: File[]) {
    const ids = await store.upload(files);
    setAttachedIds((all) => [...all, ...ids]);
  }

  function ask(question: string) {
    const update = () => {
      setActiveKey(chats.ask(question, activeKey));
      clearAttachments();
    };
    // Solo la primera pregunta mueve el cuadro para escribir.
    if (activeKey || !document.startViewTransition) return update();
    // Si el navegador saltea la animación, el cambio se hace igual.
    document.startViewTransition(() => flushSync(update)).ready.catch(() => {});
  }

  async function removeChat(key: string) {
    await chats.remove(key);
    if (key === activeKey) open("chat");
  }

  async function removeDocument(id: string) {
    await store.remove(id);
    chats.forgetDocument(id);
  }

  function drop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    void upload([...event.dataTransfer.files]);
  }

  // Todavía no se preguntó nada: la pantalla de inicio del chat.
  const starting = view === "chat" && !activeKey;

  return (
    <div className="flex h-dvh">
      <button
        type="button"
        aria-label="Cerrar barra lateral"
        inert={!sidebarOpen}
        onClick={() => setSidebarOpen(false)}
        className={`fixed inset-0 z-10 bg-ink/30 transition-opacity duration-300 lg:hidden ${sidebarOpen ? "" : "opacity-0"}`}
      />
      <div
        inert={!sidebarOpen}
        className={`fixed inset-y-0 left-0 z-20 transition-[translate,width] duration-300 ease-out lg:static lg:shrink-0 lg:overflow-hidden ${sidebarOpen ? "shadow-xl lg:w-72 lg:shadow-none" : "-translate-x-full lg:w-0 lg:translate-x-0"}`}
      >
        <Sidebar
          company={company}
          companies={companies}
          email={user.email}
          view={view}
          chats={chats}
          activeKey={activeKey}
          onNewChat={() => open("chat")}
          onOpenChat={(key) => open("chat", key)}
          onRemoveChat={removeChat}
          onOpenView={(next) => open(next)}
          onSelectCompany={onSelectCompany}
          onClose={() => setSidebarOpen(false)}
        />
      </div>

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
        className={`relative isolate flex min-w-0 flex-1 flex-col overflow-hidden ${starting ? "sky" : ""}`}
      >
        {starting && (
          <span
            aria-hidden="true"
            className="absolute top-[12vh] left-1/2 -z-10 -ml-[clamp(9rem,18vw,14rem)] size-[clamp(18rem,36vw,28rem)] animate-light rounded-full bg-white/45"
          />
        )}
        {!sidebarOpen && (
          <div className="flex animate-appear gap-1 p-2">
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
            key={activeKey ?? "new"}
            conversation={chats.conversations.find(({ key }) => key === activeKey)}
            store={store}
            attachedIds={attachedIds}
            shown={shown}
            onFiles={upload}
            onAsk={ask}
            onRetryLoad={() => activeKey && chats.load(activeKey)}
            onShow={setShown}
          />
        )}
        {view === "documents" && (
          <Documents store={store} onFiles={upload} onRemove={removeDocument} />
        )}
        {view === "people" && <People companyId={company.id} userId={user.id} />}
        {dragging && (
          <div className="pointer-events-none absolute inset-3 grid animate-appear place-items-center rounded-card border-2 border-dashed border-pen bg-page/90 text-lg font-semibold">
            Soltá los archivos para subirlos
          </div>
        )}
      </main>

      {shown &&
        ("path" in shown ? (
          <FilePanel file={shown} onClose={() => setShown(undefined)} />
        ) : (
          <SourcePanel source={shown} onClose={() => setShown(undefined)} />
        ))}
    </div>
  );
}
