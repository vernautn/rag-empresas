import type { Source } from "@/lib/api";
import { SidePanel } from "./side-panel";

export function SourcePanel({ source, onClose }: { source: Source; onClose: () => void }) {
  return (
    <SidePanel
      subject={source}
      label="Fuente citada"
      title={source.filename}
      subtitle={source.page_number === null ? undefined : `Página ${source.page_number}`}
      onClose={onClose}
    >
      <div className="flex-1 overflow-y-auto px-6 py-6">
        {/* Un párrafo por bloque: si no, el resaltador también pinta las líneas vacías. */}
        {source.content.split(/\n{2,}/).map((paragraph, index) => (
          <p key={index} className="mb-4 leading-8 break-words whitespace-pre-line">
            <mark className="marked">{paragraph}</mark>
          </p>
        ))}
      </div>
    </SidePanel>
  );
}
