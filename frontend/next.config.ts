import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  devIndicators: false, // Tapaba el botón de cerrar sesión.
  cacheComponents: true,
  partialPrefetching: true,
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
