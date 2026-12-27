import { execFileSync } from "node:child_process";
import type { Page } from "@playwright/test";
import { API, PYTHON } from "./environment";
import { ask, goTo, logIn } from "./steps";
import { expect, test } from "./world";

const COLOR = "#1f4e9c";
const DATA = {
  "Nombre legal": "Papelera Norte S.A.",
  CUIT: "30-00000000-0",
  Teléfono: "0341 555-0000",
  Dirección: "Av. Imaginaria 1234",
  Correo: "ventas@example.com",
  "Sitio web": "papelera.example",
  "Pie de página": "Documento interno",
};
const SVG = "<svg xmlns='http://www.w3.org/2000/svg' width='9' height='9'><script>alert(1)</script></svg>";

const python = (code: string, ...values: string[]) =>
  execFileSync(PYTHON, ["-c", code, ...values], { env: { ...process.env, PYTHONIOENCODING: "utf-8" } });

const drawLogo = () =>
  python(`
import sys
from PIL import Image
Image.new("RGB", (300, 100), "#c0392b").save(sys.stdout.buffer, "PNG")`);

async function chooseLogo(page: Page, name: string, buffer: Buffer) {
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: /^(Elegir|Cambiar) logo$/ }).click();
  await (await chooser).setFiles({ name, mimeType: "", buffer });
}

/** El texto con su encabezado y su pie, cuántas imágenes tiene y el color de los títulos. */
async function download(page: Page, button: string) {
  const waiting = page.waitForEvent("download");
  await page.getByRole("button", { name: button }).click();
  const file = await waiting;
  const output = python(
    `
import json, sys
path, name = sys.argv[1:]
if name.endswith("pdf"):
    from pypdf import PdfReader
    [page] = PdfReader(path).pages
    found = [page.extract_text(), len(page.images)]
else:
    from docx import Document
    from docx.oxml.ns import qn
    document = Document(open(path, "rb"))
    [section] = document.sections
    parts = [part._element for part in (section.header, document, section.footer)]
    paragraphs = [p for part in parts for p in part.iter(qn("w:p"))]
    text = "\\n".join("".join(t.text for t in p.iter(qn("w:t"))) for p in paragraphs)
    images = [image for part in parts for image in part.iter(qn("a:blip"))]
    found = [text, len(images), str(document.styles["Title"].font.color.rgb)]
print(json.dumps(found))`,
    await file.path(),
    file.suggestedFilename(),
  );
  const [text, images, color] = JSON.parse(output.toString()) as [string, number, string?];
  return { name: file.suggestedFilename(), text, images, color };
}

test("E2E-7a: los Word y los PDF salen con la imagen de la empresa", async ({ page, world }) => {
  const email = await world.office();
  const member = await world.member("caro");
  await logIn(page, email, world.password);

  await test.step("Sin configurar nada, salen como siempre", async () => {
    const answer = await ask(page, "Armame un Word con los precios");
    await answer.getByRole("button", { name: "Archivo simulado" }).click();
    const word = await download(page, "Descargar en Word");
    expect(word.text.trimStart()).toMatch(/^Archivo simulado\n/);
    expect(word.images).toBe(0);
    await page.getByRole("button", { name: "Cerrar panel" }).click();
  });

  await test.step("Carga el logo y los datos, y los ve al momento", async () => {
    await goTo(page, "Imagen de la empresa");
    await chooseLogo(page, "logo.png", drawLogo());
    for (const [label, value] of Object.entries(DATA)) {
      await page.getByLabel(label, { exact: true }).fill(value);
    }
    await page.getByLabel("Color de títulos y tablas").fill(COLOR);
    await page.getByLabel("Letra").selectOption("Arial");
    const preview = page.getByRole("region", { name: "Vista previa" });
    for (const value of Object.values(DATA)) await expect(preview).toContainText(value);
    await expect(preview.getByText("Documento de ejemplo")).toHaveCSS("color", "rgb(31, 78, 156)");
  });

  await test.step("Baja un ejemplo antes de guardar", async () => {
    for (const format of ["Word", "PDF"]) {
      const sample = await download(page, `Descargar un ejemplo en ${format}`);
      for (const value of Object.values(DATA)) expect(sample.text).toContain(value);
      expect(sample.images).toBe(1);
    }
    await page.reload();
    await goTo(page, "Imagen de la empresa");
    await expect(page.getByLabel("Nombre legal")).toHaveValue(""); // No se guardó nada.
    await expect(page.getByRole("img", { name: "Logo de la empresa" })).toHaveCount(0);
  });

  await test.step("Guarda, y sigue ahí al recargar", async () => {
    await chooseLogo(page, "logo.png", drawLogo());
    for (const [label, value] of Object.entries(DATA)) {
      await page.getByLabel(label, { exact: true }).fill(value);
    }
    await page.getByLabel("Color de títulos y tablas").fill(COLOR);
    await page.getByRole("button", { name: "Guardar" }).click();
    await expect(page.getByRole("status").filter({ hasText: "Guardado" })).toBeVisible();
    await page.reload();
    await goTo(page, "Imagen de la empresa");
    await expect(page.getByLabel("Nombre legal")).toHaveValue(DATA["Nombre legal"]);
    const logo = page.getByRole("img", { name: "Logo de la empresa" });
    await expect.poll(() => logo.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBe(300);
  });

  await test.step("El que ya estaba armado la lleva, en los dos formatos", async () => {
    await page.getByRole("button", { name: "Armame un Word con los precios", exact: true }).click();
    await page.getByRole("button", { name: "Archivo simulado" }).click();
    for (const format of ["Word", "PDF"]) {
      const file = await download(page, `Descargar en ${format}`);
      for (const value of [...Object.values(DATA), "Tornillo", "Página 1"]) {
        expect(file.text).toContain(value);
      }
      expect(file.images).toBe(1);
      if (format === "Word") expect(file.color).toBe(COLOR.slice(1).toUpperCase());
    }
  });

  await test.step("Quien no administra la usa, pero no la cambia", async () => {
    await page.getByRole("button", { name: "Cerrar panel" }).click();
    await page.getByRole("button", { name: "Cerrar sesión" }).click();
    await logIn(page, member, world.password);
    const answer = await ask(page, "Armame un Word con los precios");
    await answer.getByRole("button", { name: "Archivo simulado" }).click();
    expect((await download(page, "Descargar en PDF")).text).toContain(DATA["Nombre legal"]);
    await expect(page.getByRole("button", { name: "Personas" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Imagen de la empresa" })).toHaveCount(0);
  });
});

test("E2E-7b: rechaza lo que no es un logo, y dice por qué", async ({ page, world }) => {
  await logIn(page, await world.office(), world.password);
  await goTo(page, "Imagen de la empresa");
  const problem = page.getByRole("main").getByRole("alert");
  const logo = page.getByRole("img", { name: "Logo de la empresa" });
  const png = drawLogo();
  const cases = [
    { name: "logo.svg", content: Buffer.from(SVG), reason: "imagen PNG, JPG o WEBP" },
    { name: "logo.png", content: Buffer.from(SVG), reason: "imagen PNG, JPG o WEBP" },
    { name: "logo.png", content: Buffer.from("%PDF-1.4"), reason: "imagen PNG, JPG o WEBP" },
    {
      name: "grande.png",
      content: Buffer.concat([png, Buffer.alloc(5 * 1024 * 1024)]),
      reason: "2 MB",
    },
  ];
  for (const { name, content, reason } of cases) {
    await chooseLogo(page, name, content);
    await expect(problem).toContainText(reason);
    await expect(logo).toHaveCount(0);
    // Con uno que sirve, el motivo se va.
    await chooseLogo(page, "logo.png", png);
    await expect(logo).toBeVisible();
    await expect(problem).toHaveCount(0);
    await page.getByRole("button", { name: "Quitar logo" }).click();
  }

  // Sin la pantalla de por medio, los rechaza la API.
  const [request] = await Promise.all([
    page.waitForRequest((sent) => sent.url().endsWith("/brand") && sent.method() === "PUT"),
    page.getByRole("button", { name: "Guardar" }).click(),
  ]);
  const { authorization } = await request.allHeaders();
  for (const { name, content, reason } of cases) {
    const response = await page.request.put(request.url(), {
      headers: { authorization },
      multipart: { logo: { name, mimeType: "image/png", buffer: content } },
    });
    expect([413, 415]).toContain(response.status());
    expect((await response.json()).detail).toContain(reason);
  }
  expect((await page.request.get(`${request.url()}/logo`, { headers: { authorization } })).status()).toBe(404);
});

test("E2E-7c: otra persona no la cambia ni ve el logo por la API", async ({ page, browser, world }) => {
  await logIn(page, await world.office(), world.password);
  await goTo(page, "Imagen de la empresa");
  await chooseLogo(page, "logo.png", drawLogo());
  const [saved] = await Promise.all([
    page.waitForRequest((sent) => sent.url().endsWith("/brand") && sent.method() === "PUT"),
    page.getByRole("button", { name: "Guardar" }).click(),
  ]);
  await expect(page.getByRole("status").filter({ hasText: "Guardado" })).toBeVisible();

  const member = await world.member("dani");
  const { email: stranger } = await world.account("eva");
  for (const [email, status] of [
    [member, 403],
    [stranger, 404],
  ] as const) {
    const context = await browser.newContext();
    const other = await context.newPage();
    const asked = other.waitForRequest(
      (sent) => sent.url() === `${API}/companies` && "authorization" in sent.headers(),
    );
    await logIn(other, email, world.password);
    const { authorization } = await (await asked).allHeaders();
    const options = { headers: { authorization } };
    const change = { ...options, multipart: { legal_name: "Otra" } };
    expect((await other.request.put(saved.url(), change)).status()).toBe(status);
    expect((await other.request.get(saved.url(), options)).status()).toBe(status);
    expect((await other.request.get(`${saved.url()}/logo`, options)).status()).toBe(status);
    await context.close();
  }
  await page.reload();
  await goTo(page, "Imagen de la empresa");
  await expect(page.getByRole("img", { name: "Logo de la empresa" })).toBeVisible();
  await expect(page.getByLabel("Nombre legal")).toHaveValue("");
});
