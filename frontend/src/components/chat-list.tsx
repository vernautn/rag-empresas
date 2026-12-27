"use client";

import { type FormEvent, useState } from "react";
import { errorMessage } from "@/lib/api";
import { useChatSearch } from "@/lib/use-chat-search";
import { type Conversation, isAnswering, type useConversations } from "@/lib/use-conversations";
import { ConfirmButton } from "./confirm-button";
import { Icon } from "./icons";

type Props = {
  companyId: string;
  chats: ReturnType<typeof useConversations>;
  /** El que está abierto. */
  currentKey?: string;
  onOpen: (key: string) => void;
  onRemove: (key: string) => Promise<void>;
};

export function ChatList({ companyId, chats, currentKey, onOpen, onRemove }: Props) {
  const search = useChatSearch(companyId, chats.add);
  const { conversations } = chats;
  const shown = search.active
    ? (search.found ?? []).flatMap(({ id, excerpt }) => {
        const chat = conversations.find((item) => item.id === id);
        return chat ? [{ chat, excerpt }] : [];
      })
    : conversations.map((chat) => ({ chat, excerpt: null }));

  return (
    <div className="mt-6 flex min-h-0 flex-1 flex-col">
      {chats.listError && (
        <p role="alert" className="px-6 pb-2 text-sm text-fault">
          {chats.listError}{" "}
          <button type="button" onClick={chats.refresh} className="link">
            Reintentar
          </button>
        </p>
      )}
      {conversations.length > 0 && (
        <>
          <div className="px-3 pb-2">
            <h2 className="px-3 pb-1.5 text-sm font-semibold tracking-normal">Chats</h2>
            <input
              type="search"
              aria-label="Buscar en los chats"
              placeholder="Buscar en los chats"
              maxLength={200}
              value={search.text}
              onChange={(event) => search.setText(event.target.value)}
              className="field text-base lg:text-[0.9375rem]"
            />
            <div role="status" className="px-3 text-sm text-faded">
              {search.active && !search.error && (search.searching || shown.length === 0) && (
                <p className="pt-2 break-words">
                  {search.searching ? "Buscando…" : `No hay chats con “${search.text.trim()}”.`}
                </p>
              )}
            </div>
            {search.active && search.error && (
              <p role="alert" className="px-3 pt-2 text-sm text-fault">
                {search.error}{" "}
                <button type="button" onClick={search.retry} className="link">
                  Reintentar
                </button>
              </p>
            )}
          </div>
          <ul className="min-h-0 flex-1 overflow-y-auto px-3 pb-3">
            {shown.map(({ chat, excerpt }) => (
              <ChatItem
                key={chat.key}
                chat={chat}
                excerpt={excerpt}
                current={chat.key === currentKey}
                onOpen={() => onOpen(chat.key)}
                onRename={(title) => chats.rename(chat.key, title)}
                onRemove={() => onRemove(chat.key)}
              />
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

type ItemProps = {
  chat: Conversation;
  excerpt: string | null;
  current: boolean;
  onOpen: () => void;
  onRename: (title: string) => Promise<void>;
  onRemove: () => Promise<void>;
};

function ChatItem({ chat, excerpt, current, onOpen, onRename, onRemove }: ItemProps) {
  const [renaming, setRenaming] = useState(false);
  /** Al terminar, el foco vuelve al chat. */
  const [renamed, setRenamed] = useState(false);

  if (renaming) {
    return (
      <li className="py-1">
        <RenameForm
          title={chat.title}
          onSave={onRename}
          onClose={() => {
            setRenaming(false);
            setRenamed(true);
          }}
        />
      </li>
    );
  }
  return (
    <li
      className={`group flex animate-appear items-center rounded-control pr-1 transition-colors ${current ? "bg-soft" : "text-faded hover:bg-page hover:text-ink"}`}
    >
      <button
        type="button"
        autoFocus={renamed}
        aria-current={current ? "page" : undefined}
        title={chat.title}
        onClick={onOpen}
        className="min-w-0 flex-1 rounded-control px-3 py-2 text-left"
      >
        <span className="block truncate">{chat.title}</span>
        {excerpt && (
          <span className="line-clamp-3 text-sm break-words text-faded">{excerpt}</span>
        )}
      </button>
      {!isAnswering(chat) && (
        <div
          className={`flex items-center ${current ? "" : "sr-only group-hover:not-sr-only focus-within:not-sr-only"}`}
        >
          {chat.id && (
            <button
              type="button"
              aria-label={`Renombrar el chat ${chat.title}`}
              title="Renombrar"
              onClick={() => setRenaming(true)}
              className="icon-button"
            >
              <Icon name="edit" size={18} />
            </button>
          )}
          <ConfirmButton action="Borrar" subject={`el chat ${chat.title}`} onConfirm={onRemove} />
        </div>
      )}
    </li>
  );
}

type RenameProps = {
  title: string;
  onSave: (title: string) => Promise<void>;
  onClose: () => void;
};

/** También guarda con Enter y cancela con Escape. */
function RenameForm({ title, onSave, onClose }: RenameProps) {
  const [value, setValue] = useState(title);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string>();
  const changed = value.trim() && value.trim() !== title;

  async function save(event: FormEvent) {
    event.preventDefault();
    if (saving) return;
    if (!changed) return onClose();
    setSaving(true);
    setError(undefined);
    try {
      await onSave(value.trim());
      onClose();
    } catch (cause) {
      setError(errorMessage(cause));
      setSaving(false);
    }
  }

  return (
    <form
      onSubmit={save}
      onBlur={(event) => {
        if (!changed && !event.currentTarget.contains(event.relatedTarget)) onClose();
      }}
    >
      <input
        autoFocus
        aria-label="Nombre del chat"
        maxLength={200}
        readOnly={saving}
        value={value}
        onFocus={(event) => event.target.select()}
        onChange={(event) => setValue(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Escape") onClose();
        }}
        className="field text-base lg:text-[0.9375rem]"
      />
      <div className="flex gap-1 pt-1.5 text-sm">
        <button
          type="submit"
          disabled={saving || !value.trim()}
          className="rounded-full bg-pen px-3 py-1.5 font-bold text-white disabled:opacity-50"
        >
          Guardar
        </button>
        <button
          type="button"
          disabled={saving}
          onClick={onClose}
          className="rounded-full px-3 py-1.5 font-medium hover:bg-soft"
        >
          Cancelar
        </button>
      </div>
      {error && (
        <p role="alert" className="px-3 pt-1 text-sm text-fault">
          {error}
        </p>
      )}
    </form>
  );
}
