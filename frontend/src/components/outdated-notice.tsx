import { Icon } from "./icons";

const list = new Intl.ListFormat("es");

/** Avisa que una respuesta, o el archivo que armó, tiene datos que pueden haber cambiado. */
export function OutdatedNotice({ names }: { names: string[] }) {
  return (
    <p className="flex gap-2 rounded-control bg-wait-soft px-3 py-2 text-sm font-medium text-wait">
      <Icon name="activity" size={18} />
      <span className="min-w-0 break-words">Usó una versión anterior de {list.format(names)}</span>
    </p>
  );
}
