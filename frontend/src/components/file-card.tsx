import type { GeneratedFile } from "@/lib/api";
import { Icon } from "./icons";

type Props = { file: GeneratedFile; open: boolean; onOpen: () => void };

export function FileCard({ file, open, onOpen }: Props) {
  return (
    <button
      type="button"
      aria-pressed={open}
      onClick={onOpen}
      className="group flex w-full max-w-md items-center gap-3 rounded-2xl bg-page p-3 pr-4 text-left transition-colors hover:bg-soft aria-pressed:bg-soft"
    >
      <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-sheet text-pen">
        <Icon name={file.name.endsWith(".xlsx") ? "table" : "file"} />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block font-semibold break-words">{withoutExtension(file.name)}</span>
        <span className="block text-sm text-faded">{fileType(file.name)}</span>
      </span>
      <span className="shrink-0 font-semibold text-pen">{open ? "Abierto" : "Ver"}</span>
    </button>
  );
}

export const withoutExtension = (name: string) => name.replace(/\.\w+$/, "");

export const fileType = (name: string) => (name.endsWith(".xlsx") ? "Excel" : "Word");
