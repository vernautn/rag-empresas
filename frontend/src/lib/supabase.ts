import { createClient } from "@supabase/supabase-js";

// Next reemplaza estas variables al compilar: hay que nombrarlas completas.
const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;

if (!url || !key) {
  throw new Error("Faltan las variables de Supabase. Copiá .env.example como .env.local.");
}

// Los enlaces de los correos vuelven con datos después del #. El cliente los borra al usarlos,
// así que hay que leerlos antes de crearlo.
const arrival = new URLSearchParams(
  typeof window === "undefined" ? "" : window.location.hash.slice(1),
);
export const cameToResetPassword = arrival.get("type") === "recovery";
export const linkErrorCode = arrival.get("error_code") ?? undefined;

export const supabase = createClient(url, key);
