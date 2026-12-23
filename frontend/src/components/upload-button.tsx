"use client";

import { type ReactNode, useRef } from "react";

const ACCEPT = ".pdf,.docx,.xlsx,.pptx,.csv,.txt,.png,.jpg,.jpeg,.webp";

type Props = {
  label: string;
  className: string;
  disabled: boolean;
  onFiles: (files: File[]) => void;
  children: ReactNode;
};

export function UploadButton({ label, className, disabled, onFiles, children }: Props) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <input
        ref={input}
        type="file"
        multiple
        accept={ACCEPT}
        aria-label="Elegir documentos"
        className="hidden"
        onChange={(event) => {
          onFiles([...(event.target.files ?? [])]);
          event.target.value = ""; // Permite volver a elegir el mismo archivo.
        }}
      />
      <button
        type="button"
        aria-label={label}
        title={label}
        disabled={disabled}
        onClick={() => input.current?.click()}
        className={className}
      >
        {children}
      </button>
    </>
  );
}
