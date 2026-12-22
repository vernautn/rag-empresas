import type { Metadata } from "next";
import { Archivo } from "next/font/google";
import "./globals.css";

const archivo = Archivo({
  variable: "--font-archivo",
  subsets: ["latin"],
  axes: ["wdth"],
});

export const metadata: Metadata = {
  title: "RAG Empresas",
  description: "Preguntale a los documentos de tu empresa y mirá de dónde sale cada respuesta.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="es-AR" className={`${archivo.variable} antialiased`}>
      <body>{children}</body>
    </html>
  );
}
