import type { BrandData } from "@/lib/api";
import { colorOver, textColor } from "@/lib/colors";

const FONTS = {
  "": undefined,
  arial: "Arial, Helvetica, sans-serif",
  times: '"Times New Roman", Times, serif',
  verdana: "Verdana, sans-serif",
};

const ROWS = [
  ["Tornillo", "$ 125"],
  ["Tuerca", "$ 90"],
];

/** Una hoja como la que sale, para verla mientras se cambia. */
export function BrandPreview({ data, logoUrl }: { data: BrandData; logoUrl?: string }) {
  const { legal_name, tax_number, address, phone, email, website, footer, color, font } = data;
  const contact = [phone, email, website].filter((text) => text.trim()).join(" · ");
  const details = [tax_number.trim() && `CUIT ${tax_number}`, address, contact].filter((text) => text.trim());
  const accent = color ? { color: textColor(color) } : undefined;
  return (
    <div
      style={{ fontFamily: FONTS[font] }}
      className="flex aspect-[1/1.25] flex-col rounded-md bg-sheet px-7 py-6 text-[0.6875rem] leading-relaxed break-words shadow-float"
    >
      <div className="flex items-start gap-4">
        {logoUrl && (
          // eslint-disable-next-line @next/next/no-img-element -- Está en la memoria.
          <img src={logoUrl} alt="" className="max-h-9 max-w-28 object-contain object-left-top" />
        )}
        <div className={`min-w-0 flex-1 text-[0.5625rem] leading-snug ${logoUrl ? "text-right" : ""}`}>
          <p className="text-xs font-bold">{legal_name}</p>
          {details.map((line, index) => (
            <p key={index}>{line}</p>
          ))}
        </div>
      </div>

      <p className="mt-4 text-lg leading-tight font-bold" style={accent}>
        Documento de ejemplo
      </p>
      <p className="mt-2">Este es un ejemplo de cómo salen los Word y los PDF que pedís en el chat.</p>
      <p className="mt-3 text-sm font-bold" style={accent}>
        Un subtítulo
      </p>
      <ul className="mt-1 ml-4 list-disc">
        <li>Un punto de una lista</li>
        <li>Otro punto</li>
      </ul>
      <table className="mt-3 w-full text-left">
        <thead>
          <tr
            className="bg-soft"
            style={color ? { background: color, color: colorOver(color) } : undefined}
          >
            <th className="px-2 py-1">Producto</th>
            <th className="px-2 py-1">Precio</th>
          </tr>
        </thead>
        <tbody>
          {ROWS.map(([product, price]) => (
            <tr key={product} className="border-b border-edge">
              <td className="px-2 py-1">{product}</td>
              <td className="px-2 py-1">{price}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="mt-auto flex justify-between gap-6 pt-4 text-[0.5625rem] leading-snug">
        <span className="min-w-0">{footer}</span>
        <span className="shrink-0">Página 1</span>
      </div>
    </div>
  );
}
