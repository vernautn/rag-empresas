import type { Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { BACKEND, PYTHON } from "./environment";
import { goTo, logIn, upload } from "./steps";
import { expect, test } from "./world";

const OLD = `Contrato de alquiler
El alquiler es de $ 100.000 por mes
El plazo es de 24 meses
Se admiten mascotas`;
const NEW = `Contrato de alquiler
El alquiler es de $ 150.000 por mes
El plazo es de 36 meses
Se admiten mascotas
La multa por atraso es del 10%`;

/** Un PDF con una página por cada texto. */
const pdf = (...pages: string[]) =>
  execFileSync(
    PYTHON,
    ["-c", "import json, sys; from tests.helpers import make_pdf; sys.stdout.buffer.write(make_pdf(*json.load(sys.stdin)))"],
    { cwd: BACKEND, input: JSON.stringify(pages) },
  );

async function choose(page: Page, ...documents: string[]) {
  await page.getByRole("button", { name: "Nuevo chat" }).click();
  await page.getByTitle("Elegir con qué documentos responder").click();
  for (const name of documents) await page.getByRole("checkbox", { name }).check();
}

const used = (page: Page) =>
  page.getByRole("listitem").filter({ hasText: "Documentos leídos enteros" });
const latest = (page: Page) => page.getByRole("article").last();

test("E2E-6a: resumir un documento con un dato clave en la última página", async ({
  page,
  world,
}) => {
  await logIn(page, await world.office(), world.password);
  await goTo(page, "Documentos");
  const pages = ["El alquiler es de 100", "Se paga del 1 al 10", "La multa es del 7 por ciento"];
  await upload(page, "Subir documentos", "Contrato.pdf", pdf(...pages));

  await choose(page, "Contrato.pdf");
  await expect(page.getByText("Quedan 30 de 30 lecturas este mes")).toBeVisible();
  await page.getByRole("button", { name: "Resumir", exact: true }).click();
  await expect(latest(page)).toContainText("Resumí Contrato.pdf");
  await expect(latest(page)).toContainText("La multa es del 7 por ciento (pág. 3)");
  await expect(page.getByText("Quedan 29 de 30 lecturas este mes")).toBeVisible();

  await test.step("La fuente abre esa página, y al recargar sigue igual", async () => {
    await latest(page).getByRole("button", { name: /Contrato\.pdf.*pág\. 3/ }).click();
    const panel = page.getByRole("region", { name: "Fuente citada" });
    await expect(panel.getByText("La multa es del 7 por ciento")).toBeVisible();
    await page.reload();
    await page.getByRole("button", { name: "Resumí Contrato.pdf", exact: true }).click();
    await expect(latest(page)).toContainText("La multa es del 7 por ciento (pág. 3)");
  });
});

test("E2E-6b: comparar dos contratos con tres cosas distintas", async ({ page, world }) => {
  await logIn(page, await world.office(), world.password);
  await goTo(page, "Documentos");
  await upload(page, "Subir documentos", "Contrato 2025.txt", OLD);
  await upload(page, "Subir documentos", "Contrato 2026.txt", NEW);

  const check = async () => {
    const answer = latest(page);
    await expect(answer).toContainText("Contrato 2026.txt: «La multa por atraso es del 10%»");
    for (const [before, after] of [
      ["El alquiler es de $ 100.000 por mes", "El alquiler es de $ 150.000 por mes"],
      ["El plazo es de 24 meses", "El plazo es de 36 meses"],
    ]) {
      await expect(answer).toContainText(`Contrato 2025.txt: «${before}»`);
      await expect(answer).toContainText(`Contrato 2026.txt: «${after}»`);
    }
    await expect(answer).not.toContainText("mascotas");
  };
  await test.step("Eligiéndolos", async () => {
    await choose(page, "Contrato 2026.txt", "Contrato 2025.txt");
    await page.getByRole("button", { name: "Comparar", exact: true }).click();
    await expect(latest(page)).toContainText("Compará Contrato 2025.txt con Contrato 2026.txt");
    await check();
  });

  await test.step("Pidiéndolo en el chat, sin decir cuáles", async () => {
    await page.getByRole("button", { name: "Nuevo chat" }).click();
    await page.getByRole("textbox", { name: "Tu pregunta" }).fill("Compará los dos contratos");
    await page.getByRole("textbox", { name: "Tu pregunta" }).press("Enter");
    const offered = page.getByRole("list", { name: "Documentos para comparar" });
    await expect(latest(page)).toContainText("¿Cuáles querés que compare?");
    await offered.getByRole("button", { name: "Contrato 2025.txt" }).click();
    await offered.getByRole("button", { name: "Contrato 2026.txt" }).click();
    await expect(offered.getByRole("button", { name: "Lista de precios.csv" })).toBeDisabled();
    await latest(page).getByRole("button", { name: "Comparar", exact: true }).click();
    await check();
    await goTo(page, "Uso");
    await expect(used(page)).toContainText("4 de 30");
  });
});

test("E2E-6c: uno demasiado largo avisa sin descontar, y se puede leer una parte", async ({
  page,
  world,
}) => {
  await logIn(page, await world.office(), world.password);
  await goTo(page, "Documentos");
  const words = (number: number) =>
    Array.from({ length: 6000 }, (_, index) => `h${number}p${index}`).join(" ");
  const pages = Array.from({ length: 12 }, (_, index) => `Hoja ${index + 1} ${words(index + 1)}`);
  await upload(page, "Subir documentos", "Manual.pdf", pdf(...pages));

  await choose(page, "Manual.pdf");
  await page.getByRole("button", { name: "Resumir", exact: true }).click();
  await expect(latest(page).getByRole("alert")).toContainText(
    /Tiene unas 12 páginas y puedo leer hasta \d+ por pedido\. Elegí un rango de páginas\./,
  );
  await expect(page.getByText("Quedan 30 de 30 lecturas este mes")).toBeVisible();

  await latest(page).getByRole("spinbutton", { name: "De la página" }).fill("11");
  await latest(page).getByRole("spinbutton", { name: "a la" }).fill("12");
  await latest(page).getByRole("button", { name: "Resumir esas páginas" }).click();
  await expect(latest(page)).toContainText("Resumí Manual.pdf (páginas 11 a 12)");
  await expect(latest(page)).toContainText("Hoja 12");
  await expect(latest(page)).not.toContainText("Hoja 10");
  await goTo(page, "Uso");
  await expect(used(page)).toContainText("1 de 30");
});
