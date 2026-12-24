import type { NextConfig } from "next";

const isDev = process.env.NODE_ENV === "development";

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
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
