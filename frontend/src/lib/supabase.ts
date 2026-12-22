import { createClient } from "@supabase/supabase-js";

// Next reemplaza estas variables al compilar: hay que nombrarlas completas.
const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;

if (!url || !key) {
  throw new Error("Faltan las variables de Supabase. Copiá .env.example como .env.local.");
}

export const supabase = createClient(url, key);
