import { SidePanel } from "./side-panel";

export const HIDDEN_NOTICE = "Usó documentos que ya no podés ver";
const REPLACED_NOTICE = "Era de una versión del documento que después se reemplazó.";

type Props = {
  /** Era una fuente de un documento que se reemplazó. */
  replaced: boolean;
  onClose: () => void;
};

/** Toma el lugar de lo que estaba abierto, cuando deja de poder verse. */
export function HiddenPanel({ replaced, onClose }: Props) {
  const notice = replaced ? REPLACED_NOTICE : HIDDEN_NOTICE;
  return (
    <SidePanel
      subject={notice}
      label="Aviso"
      title="Ya no está disponible"
      onClose={onClose}
    >
      <p role="alert" className="m-6">
        {notice}
      </p>
    </SidePanel>
  );
}
