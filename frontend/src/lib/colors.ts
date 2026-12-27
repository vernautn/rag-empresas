/** Las mismas cuentas que hace la API al armar el archivo: ver `backend/app/brand.py`. */
const MIN_CONTRAST = 4.5;

const parts = (color: string) => [1, 3, 5].map((at) => parseInt(color.slice(at, at + 2), 16));

function luminance(color: string) {
  const [red, green, blue] = parts(color)
    .map((part) => part / 255)
    .map((part) => (part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4));
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

function contrast(one: string, other: string) {
  const [dark, light] = [luminance(one), luminance(other)].sort((a, b) => a - b);
  return (light + 0.05) / (dark + 0.05);
}

/** Ese color, oscurecido lo que haga falta para leerlo sobre una hoja blanca. */
export function textColor(color: string) {
  while (contrast(color, "#ffffff") < MIN_CONTRAST) {
    const darker = parts(color).map((part) => Math.trunc(part * 0.95));
    color = `#${darker.map((part) => part.toString(16).padStart(2, "0")).join("")}`;
  }
  return color;
}

/** Blanco o negro, lo que mejor se lea encima. */
export const colorOver = (background: string) =>
  contrast("#ffffff", background) >= contrast("#000000", background) ? "#ffffff" : "#000000";
