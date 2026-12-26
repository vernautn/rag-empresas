"use client";

import { useState } from "react";
import { errorMessage } from "@/lib/api";

type Props = {
  /** Verbo de la acción, por ejemplo "Borrar". */
  action: string;
  /** Sobre qué actúa, para lectores de pantalla. */
  subject?: string;
  /** Lo que hay que saber antes de confirmar algo que sí se puede deshacer. */
  warning?: string;
  disabled?: boolean;
  onConfirm: () => Promise<void>;
};

/** Pide una confirmación en el mismo lugar antes de hacer algo importante. */
export function ConfirmButton({ action, subject, warning, disabled, onConfirm }: Props) {
  const [step, setStep] = useState<"idle" | "asking" | "busy">("idle");
  const [error, setError] = useState<string>();

  async function confirm() {
    setStep("busy");
    setError(undefined);
    try {
      await onConfirm();
    } catch (cause) {
      setError(errorMessage(cause));
    }
    setStep("idle");
  }

  return (
    <div className="shrink-0 text-right text-sm">
      {step === "idle" ? (
        <button
          type="button"
          aria-label={subject && `${action} ${subject}`}
          disabled={disabled}
          onClick={() => setStep("asking")}
          className="rounded-full px-3 py-1.5 font-medium text-faded transition-colors enabled:hover:bg-soft enabled:hover:text-ink disabled:opacity-50"
        >
          {action}
        </button>
      ) : (
        <span className="flex animate-appear flex-wrap items-center justify-end gap-1">
          {warning && <span className="px-2 font-medium">{warning}</span>}
          <button
            type="button"
            autoFocus
            disabled={step === "busy"}
            onClick={confirm}
            className={`rounded-full px-3 py-1.5 font-bold text-white disabled:opacity-50 ${warning ? "bg-pen" : "bg-fault"}`}
          >
            Sí, {action.toLowerCase()}
          </button>
          <button
            type="button"
            disabled={step === "busy"}
            onClick={() => setStep("idle")}
            className="rounded-full px-3 py-1.5 font-medium hover:bg-soft"
          >
            No
          </button>
        </span>
      )}
      {error && (
        <p role="alert" className="mt-1 max-w-56 text-fault">
          {error}
        </p>
      )}
    </div>
  );
}
