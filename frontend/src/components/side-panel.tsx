"use client";

import { type ReactNode, useEffect, useRef, useState } from "react";
import { Icon } from "./icons";

type Props = {
  /** Lo que se muestra. Al cambiar, el foco vuelve al panel. */
  subject: unknown;
  label: string;
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  wide?: boolean;
  onClose: () => void;
  children: ReactNode;
};

export function SidePanel(props: Props) {
  const { subject, label, title, subtitle, actions, wide, onClose, children } = props;
  const closeButton = useRef<HTMLButtonElement>(null);
  // Se queda en pantalla hasta terminar la animación de salida.
  const [closing, setClosing] = useState(false);
  const width = wide ? "lg:w-[clamp(27rem,46vw,52rem)]" : "lg:w-[27rem]";

  // Lleva el foco al panel y, al cerrarlo, lo devuelve a lo que lo abrió.
  useEffect(() => {
    const opener = document.activeElement;
    closeButton.current?.focus();
    return () => {
      // Si lo que lo abrió ya no está, va al cuadro para preguntar, como al abrir un chat.
      const target = opener?.isConnected ? opener : document.querySelector("textarea");
      if (target instanceof HTMLElement) target.focus();
    };
  }, [subject]);

  return (
    <section
      aria-label={label}
      onKeyDown={(event) => event.key === "Escape" && setClosing(true)}
      onAnimationEnd={(event) => closing && event.target === event.currentTarget && onClose()}
      data-closing={closing || undefined}
      className={`panel fixed inset-0 z-30 overflow-hidden bg-sheet lg:static lg:shrink-0 ${width}`}
    >
      {/* Ancho fijo, para que el contenido no se reacomode mientras el panel se abre. */}
      <div className={`flex h-full flex-col border-edge lg:border-l ${width}`}>
        <div className="flex items-center gap-3 border-b border-edge py-4 pr-4 pl-6">
          <div className="min-w-0 flex-1">
            <h2 className="text-lg font-bold break-words">{title}</h2>
            {subtitle && <p className="text-sm text-faded">{subtitle}</p>}
          </div>
          {actions}
          <button
            ref={closeButton}
            type="button"
            onClick={() => setClosing(true)}
            aria-label="Cerrar panel"
            title="Cerrar panel"
            className="icon-button"
          >
            <Icon name="close" />
          </button>
        </div>
        {children}
      </div>
    </section>
  );
}
