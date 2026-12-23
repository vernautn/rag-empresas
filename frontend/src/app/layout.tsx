import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "RAG Empresas",
  description: "Preguntale a los documentos de tu empresa y mirá de dónde sale cada respuesta.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="es-AR" className="antialiased">
      <body>{children}</body>
    </html>
  );
}
