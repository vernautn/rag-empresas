import { execFileSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { parseEnv } from "node:util";

/** Los puertos de pruebas. En el 3000 y el 8000 está la app verdadera. */
export const WEB = "http://localhost:3010";
export const API = "http://localhost:8010";
export const MAILBOX = "http://localhost:54324";

export const BACKEND = join(__dirname, "..", "..", "backend");
export const PYTHON = join(
  BACKEND,
  ".venv",
  ...(process.platform === "win32" ? ["Scripts", "python.exe"] : ["bin", "python"]),
);

export const TURN_ON = `La base de pruebas no responde.
- Si ya la habías creado, prendela. Con Docker Desktop abierto, desde la raíz: npx supabase start
- Si todavía no existe, creala. Con Docker Desktop abierto, desde backend/ corré: .\\.venv\\Scripts\\python -m scripts.local_env crear`;

/** Las mismas claves que usa la API de pruebas. */
export function testKeys(): { url: string; secretKey: string } {
  const file = join(BACKEND, ".env.pruebas");
  const keys = { ...(existsSync(file) ? parseEnv(readFileSync(file, "utf8")) : {}), ...process.env };
  const { SUPABASE_URL: url, SUPABASE_SECRET_KEY: secretKey } = keys;
  if (!url || !secretKey) throw new Error(TURN_ON);
  // Con esa clave se borran empresas y cuentas: nunca en otra computadora.
  if (!["localhost", "127.0.0.1", "[::1]"].includes(new URL(url).hostname)) {
    throw new Error("SUPABASE_URL tiene que ser de esta computadora. Revisá backend/.env.pruebas.");
  }
  return { url, secretKey };
}

/** Directo a la base de pruebas: la clave de la app no puede tocar empresas ni personas. */
export function sql(query: string) {
  const container = "supabase_db_rag-empresas-pruebas";
  const psql = ["psql", "--username=postgres", "--quiet", "--set=ON_ERROR_STOP=1"];
  execFileSync("docker", ["exec", "--interactive", container, ...psql], { input: query });
}
