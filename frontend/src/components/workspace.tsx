"use client";

import { type DragEvent, useEffect, useEffectEvent, useState } from "react";
import { flushSync } from "react-dom";
import type { Company, GeneratedFile, ReadingChoice, Source } from "@/lib/api";
import { useConversations } from "@/lib/use-conversations";
import { useDates } from "@/lib/use-dates";
import { useDocuments } from "@/lib/use-documents";
import { useFolders } from "@/lib/use-folders";
import { Activity } from "./activity";
import type { User } from "./app";
import { Brand } from "./brand";
import { Chat } from "./chat";
import { Dates } from "./dates";
import { Documents } from "./documents";
import { DuplicateDialog } from "./duplicate-dialog";
import { FilePanel } from "./file-panel";
import { HiddenPanel } from "./hidden-panel";
import { Icon } from "./icons";
import { People } from "./people";
import { Alerts, Sidebar } from "./sidebar";
import { SourcePanel } from "./source-panel";
import { Usage } from "./usage";

export type View = "chat" | "documents" | "dates" | "people" | "activity" | "usage" | "brand";

/** Lo que está abierto en el panel del costado. */
export type Shown = Source | GeneratedFile;

type Props = {
  company: Company;
  companies: Company[];
  user: User;
  onSelectCompany: (id: string) => void;
};

const isWide = () => window.matchMedia("(min-width: 64rem)").matches;
/** Si entran la barra, el chat y el panel del costado sin apretarse. */
const fitsAll = () => window.matchMedia("(min-width: 80rem)").matches;

export function Workspace({ company, companies, user, onSelectCompany }: Props) {
  const store = useDocuments(company.id);
  const foldersStore = useFolders(company.id);
  const dates = useDates(company.id, store.documents);
  const chats = useConversations(company.id);
  const [view, setView] = useState<View>("chat");
  const [sidebarOpen, setSidebarOpen] = useState(isWide);
  /** La escondió el panel del costado para tener lugar: al cerrarlo, vuelve. */
  const [sidebarWaiting, setSidebarWaiting] = useState(false);
  const [activeKey, setActiveKey] = useState<string>();
  const [attachedIds, setAttachedIds] = useState<string[]>([]);
  /** La carpeta abierta en Documentos. */
  const [folderId, setFolderId] = useState<string>();
  /** Los documentos elegidos para un chat que todavía no empezó. */
  const [newScope, setNewScope] = useState<string[]>([]);
  const [shown, setShown] = useState<Shown>();
  const [dragging, setDragging] = useState(false);

  const conversation = chats.conversations.find(({ key }) => key === activeKey);
  // Uno que se borró, o que ya no se puede ver, deja de contar. De uno reemplazado, el de hoy.
  const chosen = (conversation?.documentIds ?? newScope).flatMap((id) => store.find(id)?.id ?? []);
  const scope = [...new Set(chosen)];
  /** La respuesta de lo que está abierto al costado. No está si se ocultó o se reemplazó. */
  const shownFrom = conversation?.exchanges?.find(({ answer }) =>
    [answer?.file, ...(answer?.sources ?? [])].includes(shown),
  );
  const lost =
    shown &&
    (view === "dates" && "document_id" in shown
      ? !dates.found?.dates.some(({ document_id }) => document_id === shown.document_id)
      : conversation?.exchanges && !shownFrom);
  const folder =
    view === "documents" ? foldersStore.folders.find(({ id }) => id === folderId) : undefined;

  // Al terminar de reemplazarse uno, lo que ya se respondió con el anterior lleva un aviso.
  const replaced = store.documents?.flatMap(({ previous_ids }) => previous_ids).length;
  const onReplaced = useEffectEvent(() => {
    if (activeKey) void chats.load(activeKey);
  });
  useEffect(() => {
    if (replaced) onReplaced();
  }, [replaced]);

  function show(next: Shown) {
    setShown(next);
    if (sidebarOpen && !fitsAll()) {
      setSidebarOpen(false);
      setSidebarWaiting(true);
    }
  }

  function closePanel() {
    setShown(undefined);
    // Más angosta, la barra va encima del contenido: ahí queda cerrada.
    if (sidebarWaiting) toggleSidebar(isWide());
  }

  function toggleSidebar(open: boolean) {
    setSidebarOpen(open);
    setSidebarWaiting(false);
  }

  function clearAttachments() {
    setAttachedIds([]);
    store.clearRejected();
  }

  function open(next: View, chatKey?: string) {
    setView(next);
    setActiveKey(chatKey);
    if (chatKey) void chats.load(chatKey);
    clearAttachments();
    setNewScope([]);
    setFolderId(undefined);
    closePanel();
    if (next === "documents") {
      // Otra persona pudo haber cambiado algo.
      void store.refresh();
      void foldersStore.refresh();
    }
    if (next === "documents" || next === "dates") void dates.refresh();
    if (!isWide()) toggleSidebar(false);
  }

  async function upload(files: File[]) {
    const ids = await store.upload(files, folder?.id);
    setAttachedIds((all) => [...all, ...ids]);
  }

  const ask = (question: string) => start(() => chats.ask(question, scope, activeKey));

  function read(reading: ReadingChoice[]) {
    const names = reading.map(({ document_id: id }) => store.find(id)?.filename ?? "el documento");
    start(() => chats.read(reading, names, activeKey));
  }

  /** `send` devuelve en qué chat quedó. */
  function start(send: () => string) {
    const update = () => {
      setActiveKey(send());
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

  // En la demo no se puede cambiar nada: ahí no hay cómo subir archivos.
  const onFiles = company.only_look ? undefined : upload;
  // Todavía no se preguntó nada: la pantalla de inicio del chat.
  const starting = view === "chat" && !activeKey;

  return (
    <div className="flex h-dvh">
      {store.question && (
        <DuplicateDialog
          // Con dos preguntas seguidas del mismo documento, igual empieza de cero.
          key={store.question.key}
          question={store.question}
        />
      )}
      <button
        type="button"
        aria-label="Cerrar barra lateral"
        inert={!sidebarOpen}
        onClick={() => toggleSidebar(false)}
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
          alerts={dates.alerts}
          onNewChat={() => open("chat")}
          onOpenChat={(key) => open("chat", key)}
          onRemoveChat={removeChat}
          onOpenView={(next) => open(next)}
          onSelectCompany={onSelectCompany}
          onClose={() => toggleSidebar(false)}
        />
      </div>

      <main
        onDragOver={(event) => {
          if (!onFiles || !event.dataTransfer.types.includes("Files")) return;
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
              onClick={() => toggleSidebar(true)}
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
            {dates.alerts > 0 && (
              <button
                type="button"
                title="Vencimientos"
                onClick={() => open("dates")}
                className="ml-auto flex items-center gap-2 rounded-control px-2 text-faded hover:bg-soft hover:text-ink"
              >
                <Icon name="bell" />
                <span className="sr-only">Vencimientos:</span>
                <Alerts count={dates.alerts} />
              </button>
            )}
          </div>
        )}
        {view === "chat" && (
          <Chat
            key={activeKey ?? "new"}
            companyId={company.id}
            conversation={conversation}
            store={store}
            folders={foldersStore.folders}
            scope={scope}
            attachedIds={attachedIds}
            shown={shown}
            isDemo={company.only_look}
            onFiles={onFiles}
            onScope={(ids) =>
              activeKey ? chats.setDocumentIds(activeKey, ids) : setNewScope(ids)
            }
            onAsk={ask}
            onRead={read}
            onRetryLoad={() => activeKey && chats.load(activeKey)}
            onShow={show}
          />
        )}
        {view === "documents" && (
          <Documents
            companyId={company.id}
            isAdmin={company.is_admin}
            store={store}
            foldersStore={foldersStore}
            folderId={folderId}
            onOpenFolder={(id) => {
              setFolderId(id);
              store.clearRejected();
            }}
            onFiles={onFiles}
            onRemove={removeDocument}
            dates={dates.found?.dates ?? []}
            onOpenDates={() => open("dates")}
          />
        )}
        {view === "dates" && <Dates isAdmin={company.is_admin} store={dates} onShow={show} />}
        {view === "people" && (
          <People companyId={company.id} userId={user.id} isAdmin={company.is_admin} />
        )}
        {view === "activity" && <Activity companyId={company.id} />}
        {view === "usage" && <Usage companyId={company.id} />}
        {view === "brand" && <Brand companyId={company.id} />}
        {dragging && (
          <div className="pointer-events-none absolute inset-3 grid animate-appear place-items-center rounded-card border-2 border-dashed border-pen bg-page/90 text-lg font-semibold">
            Soltá los archivos para subirlos{folder ? ` a ${folder.name}` : ""}
          </div>
        )}
      </main>

      {shown &&
        (lost ? (
          <HiddenPanel
            replaced={
              "document_id" in shown &&
              Boolean(store.find(shown.document_id)?.previous_ids.includes(shown.document_id))
            }
            onClose={closePanel}
          />
        ) : "path" in shown ? (
          <FilePanel
            file={shown}
            outdated={shownFrom?.answer?.outdated ?? []}
            onError={async () => {
              if (activeKey) await chats.load(activeKey);
            }}
            onClose={closePanel}
          />
        ) : (
          <SourcePanel source={shown} onClose={closePanel} />
        ))}
    </div>
  );
}
