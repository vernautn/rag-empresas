import type { ReactNode } from "react";
import { Logo } from "./logo";

/** Pantalla con una sola cosa para resolver antes de entrar. */
export function CardScreen({ children }: { children: ReactNode }) {
  return (
    <main className="min-h-dvh px-4 py-6 sm:px-8">
      <Logo />
      <div className="card mx-auto mt-[12vh] max-w-md animate-rise p-6 sm:p-8">{children}</div>
    </main>
  );
}
