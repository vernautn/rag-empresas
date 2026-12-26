import { SidePanel } from "./side-panel";

export const HIDDEN_NOTICE = "Usó documentos que ya no podés ver";

/** Reemplaza al archivo o a la fuente que estaba abierta cuando la persona perdió el acceso. */
export function HiddenPanel({ onClose }: { onClose: () => void }) {
  return (
    <SidePanel
      subject={HIDDEN_NOTICE}
      label="Aviso"
      title="Ya no está disponible"
      onClose={onClose}
    >
      <p role="alert" className="m-6">
        {HIDDEN_NOTICE}
      </p>
    </SidePanel>
  );
}
