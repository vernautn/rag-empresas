"use client";

import { useState } from "react";
import { errorMessage } from "@/lib/api";

type Props = {
  /** Verbo de la acción, por ejemplo "Borrar". */
  action: string;
  /** Sobre qué actúa, para lectores de pantalla. */
  subject: string;
  onConfirm: () => Promise<void>;
};

/** Pide una confirmación en el mismo lugar antes de hacer algo que no se puede deshacer. */
export function ConfirmButton({ action, subject, onConfirm }: Props) {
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
          aria-label={`${action} ${subject}`}
          onClick={() => setStep("asking")}
          className="rounded-full px-3 py-1.5 font-medium text-faded transition-colors hover:bg-soft hover:text-ink"
        >
          {action}
        </button>
      ) : (
        <span className="flex animate-appear gap-1">
          <button
            type="button"
            autoFocus
            disabled={step === "busy"}
            onClick={confirm}
            className="rounded-full bg-fault px-3 py-1.5 font-bold text-white disabled:opacity-50"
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
