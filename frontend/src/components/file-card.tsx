import type { FileFormat, GeneratedFile } from "@/lib/api";
import { Icon } from "./icons";

type Props = { file: GeneratedFile; open: boolean; onOpen: () => void };

export function FileCard({ file, open, onOpen }: Props) {
  return (
    <button
      type="button"
      aria-pressed={open}
      onClick={onOpen}
      className="group flex w-full max-w-md flex-wrap items-center gap-x-3 gap-y-1 rounded-2xl bg-page p-3 pr-4 text-left transition-colors hover:bg-soft aria-pressed:bg-soft"
    >
      <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-sheet text-pen">
        <Icon name={file.formats[0] === "xlsx" ? "table" : "file"} />
      </span>
      <span className="min-w-0 flex-1 basis-24">
        <span className="block font-semibold break-words">{withoutExtension(file.name)}</span>
        <span className="block text-sm text-faded">{FORMAT[file.formats[0]]}</span>
      </span>
      <span className="shrink-0 font-semibold text-pen">{open ? "Abierto" : "Ver"}</span>
    </button>
  );
}

export const withoutExtension = (name: string) => name.replace(/\.\w+$/, "");

export const FORMAT: Record<FileFormat, string> = { docx: "Word", xlsx: "Excel", pdf: "PDF" };
