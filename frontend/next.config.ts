import { readFileSync } from "node:fs";
import { join } from "node:path";
import { parseEnv } from "node:util";
import type { NextConfig } from "next";

const isDev = process.env.NODE_ENV === "development";

const { APP_ENV } = process.env;
if (APP_ENV !== "pruebas" && APP_ENV !== "produccion") {
  throw new Error('Falta APP_ENV: tiene que ser "pruebas" o "produccion".');
}
const isTest = APP_ENV === "pruebas";

// Next completa con .env.local, que apunta a producción, cualquier variable que falte. Sin este
// control, la web de pruebas usaría los datos verdaderos sin avisar.
if (isTest) {
  const testKeys = parseEnv(readFileSync(join(__dirname, ".env.pruebas"), "utf8"));
  for (const [name, value] of Object.entries(process.env)) {
    if (name.startsWith("NEXT_PUBLIC_") && value !== testKeys[name]) {
      throw new Error(`Con APP_ENV=pruebas, ${name} tiene que salir de frontend/.env.pruebas.`);
    }
  }
  for (const name of ["NEXT_PUBLIC_SUPABASE_URL", "NEXT_PUBLIC_API_URL"]) {
    const url = URL.parse(process.env[name] ?? "");
    const isLocal = ["localhost", "127.0.0.1", "[::1]"].includes(url?.hostname ?? "");
    // En el 8000 de esta computadora está la API verdadera.
    if (!isLocal || !/^https?:$/.test(url?.protocol ?? "") || url?.port === "8000") {
      throw new Error(`Con APP_ENV=pruebas, ${name} tiene que ser la de pruebas de esta computadora.`);
    }
  }
}

// Sin estas, la web publicada buscaría la API en la computadora de quien la visita.
for (const name of [
  "NEXT_PUBLIC_API_URL",
  "NEXT_PUBLIC_SUPABASE_URL",
  "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY",
]) {
  if (process.env.VERCEL && !process.env[name]) {
    throw new Error(`Falta ${name} en Vercel, en Environment Variables. Ver docs/publicar.md.`);
  }
}

// La página solo puede hablar con su propio servidor, la API y Supabase: si algún día se colara
// código ajeno, no podría mandar los datos a otro lado.
const connections = [
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000",
  process.env.NEXT_PUBLIC_SUPABASE_URL,
]
  .flatMap((url) => (url ? new URL(url).origin : []))
  .join(" ");

const contentSecurityPolicy = [
  "default-src 'self'",
  // Next incluye código en la página al compilarla. React usa eval solo en desarrollo.
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  `connect-src 'self' ${connections}`,
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const nextConfig: NextConfig = {
  // Cada entorno compila en su carpeta: así las dos webs pueden estar prendidas a la vez.
  distDir: isTest ? ".next-pruebas" : ".next",
  devIndicators: false, // Tapaba el botón de cerrar sesión.
  poweredByHeader: false,
  cacheComponents: true,
  partialPrefetching: true,
  headers: async () => [
    {
      source: "/:path*",
      headers: [
        { key: "Content-Security-Policy", value: contentSecurityPolicy },
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "Referrer-Policy", value: "same-origin" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
      ],
    },
  ],
  turbopack: {
    root: __dirname, // En la carpeta de arriba hay otro package-lock.json, y Next elegiría esa.
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
