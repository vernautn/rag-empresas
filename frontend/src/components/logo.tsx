/** Una hoja que habla: el documento que responde. El mismo dibujo está en `app/icon.svg`. */
export function Logo({ onColor = false }: { onColor?: boolean }) {
  return (
    <span className="flex items-center gap-2.5 text-lg font-bold tracking-tight">
      <svg aria-hidden="true" viewBox="0 0 100 100" className="size-8 shrink-0">
        <rect width="100" height="100" rx="26" className="fill-ink" />
        <path d="M31 21h25l17 17v26a6 6 0 0 1-6 6H42L25 84V27a6 6 0 0 1 6-6z" fill="white" />
        <path d="M38 52h22" stroke="#22b07a" strokeWidth="9" strokeLinecap="round" />
      </svg>
      <span>
        RAG <span className={onColor ? "text-pen lg:text-ink" : "text-pen"}>Empresas</span>
      </span>
    </span>
  );
}
