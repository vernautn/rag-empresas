import type { Page } from "@playwright/test";
import { ask, goTo, logIn } from "./steps";
import { expect, PRICES, startUp, test } from "./world";

const NEW_PRICES = "Producto;Precio\nTornillo;250\nTuerca;180\n";
const OUTDATED = `Usó una versión anterior de ${PRICES.name}`;

const file = (name: string, content: string) => ({
  name,
  mimeType: "text/csv",
  buffer: Buffer.from(content),
});
const row = (page: Page, name: string) => page.getByRole("listitem").filter({ hasText: name });

/** Con el botón de la fila. */
async function replace(page: Page, name: string, content: string, newName = name) {
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: `Reemplazar ${name}` }).click();
  await (await chooser).setFiles(file(newName, content));
}

async function choose(page: Page, ...files: ReturnType<typeof file>[]) {
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Subir documentos", exact: true }).click();
  await (await chooser).setFiles(files);
}

test("E2E-2a: el chat usa la versión nueva y olvida la anterior", async ({ page, world }) => {
  await logIn(page, await world.office(), world.password);
  const before = await ask(page, "¿Cuánto cuesta el tornillo?");
  await expect(before).toContainText("Tornillo | 125");
  await ask(page, "Armame un Excel con los precios");

  await test.step("Reemplaza la lista desde Documentos", async () => {
    await goTo(page, "Documentos");
    await replace(page, PRICES.name, NEW_PRICES);
    await expect(row(page, PRICES.name)).toContainText("Reemplazando…");
    await expect(row(page, PRICES.name)).toContainText("Listo");
    await expect(page.getByRole("listitem").filter({ hasText: ".csv" })).toHaveCount(1);
  });

  await test.step("Lo de antes lleva el aviso, y el archivo también", async () => {
    await page.getByRole("button", { name: "¿Cuánto cuesta el tornillo?", exact: true }).click();
    await expect(before).toContainText(OUTDATED);
    await page.getByRole("button", { name: "Archivo simulado" }).click();
    const panel = page.getByRole("region", { name: "Archivo" });
    await expect(panel).toContainText(OUTDATED);
    await expect(panel).toContainText("125");
    await page.getByRole("button", { name: "Cerrar panel" }).click();
  });

  await test.step("En el mismo chat responde con la nueva", async () => {
    const now = await ask(page, "¿Y ahora el tornillo?");
    await expect(now).toContainText("Tornillo | 250");
    await expect(now).not.toContainText("125");
    await expect(now).not.toContainText("versión anterior");
  });
});

test("reemplazarlo desde el chat avisa sin volver a abrirlo", async ({ page, world }) => {
  await logIn(page, await world.office(), world.password);
  const answer = await ask(page, "¿Cuánto cuesta el tornillo?");
  await answer.getByRole("button", { name: PRICES.name }).click();
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Subir documentos para toda la empresa" }).click();
  await (await chooser).setFiles(file(PRICES.name, NEW_PRICES));
  await page.getByRole("dialog").getByRole("button", { name: "Reemplazar" }).click();
  const progress = page.locator("form").getByRole("listitem").filter({ hasText: PRICES.name });
  await expect(progress).toContainText("Reemplazando…");

  await expect(answer).toContainText(OUTDATED);
  await expect(progress).toContainText("Listo");
  // La fuente que estaba abierta era de la anterior.
  await expect(page.getByRole("region", { name: "Aviso" })).toContainText("después se reemplazó");
});

test("E2E-2b y 2c: si no se puede leer la nueva, sigue la anterior", async ({ page, world }) => {
  await logIn(page, await world.office(), world.password);
  await goTo(page, "Documentos");
  const document = row(page, PRICES.name);

  await test.step("Un archivo dañado", async () => {
    await replace(page, PRICES.name, "%PDF-1.4 roto", "Lista nueva.pdf");
    await expect(document).toContainText(
      "No se pudo reemplazar: No se pudo leer el PDF. Puede estar dañado. Sigue la versión anterior.",
    );
    await expect(document).toContainText("Listo");
    await document.getByRole("button", { name: "Entendido" }).click();
    await expect(document).not.toContainText("No se pudo reemplazar");
  });

  await test.step("El servidor se reinicia mientras la lee", async () => {
    await world.interruptReplacement();
    await page.reload();
    await goTo(page, "Documentos");
    await expect(document).toContainText("Reemplazando…");
    startUp();
    await expect(document).toContainText("Volvé a subirlo. Sigue la versión anterior.");
  });

  await goTo(page, "Documentos");
  await page.getByRole("button", { name: "Nuevo chat" }).click();
  await expect(await ask(page, "¿Cuánto cuesta el tornillo?")).toContainText("Tornillo | 125");
});

test("al subir uno repetido, pregunta antes", async ({ page, world }) => {
  await logIn(page, await world.office(), world.password);
  await goTo(page, "Documentos");
  const dialog = page.getByRole("dialog", { name: `«${PRICES.name}»` });
  const documents = page.getByRole("listitem").filter({ hasText: ".csv" });

  await test.step("Cancelar, también con Escape, no sube nada", async () => {
    await choose(page, file(PRICES.name, NEW_PRICES));
    await expect(dialog).toContainText("queda solo el nuevo");
    await expect(dialog.getByRole("checkbox")).toHaveCount(0);
    await dialog.getByRole("button", { name: "Cancelar" }).click();
    await expect(dialog).toBeHidden();
    await choose(page, file(PRICES.name, NEW_PRICES));
    await expect(dialog).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
    await expect(documents).toHaveCount(1);
  });

  await test.step("Guardar los dos", async () => {
    await choose(page, file(PRICES.name, "Producto;Precio\nArandela;10\n"));
    await dialog.getByRole("button", { name: "Guardar los dos" }).click();
    await expect(documents).toHaveCount(2);
  });

  await test.step("El mismo contenido no se sube dos veces", async () => {
    await choose(page, file("Otro nombre.csv", PRICES.content));
    await expect(
      page.getByText(`Otro nombre.csv: Ese archivo ya está subido como «${PRICES.name}»`),
    ).toBeVisible();
    await expect(documents).toHaveCount(2);
  });

  await test.step("La misma respuesta para todos", async () => {
    await choose(page, file("Stock.csv", "Producto;Cantidad\nTuerca;4\n"));
    await expect(documents).toHaveCount(3);
    await choose(
      page,
      file("Stock.csv", "Producto;Cantidad\nTuerca;5\n"),
      file(PRICES.name, NEW_PRICES),
      file("Nuevo.csv", "Producto;Color\nTuerca;gris\n"),
    );
    const first = page.getByRole("dialog", { name: "«Stock.csv»" });
    await first.getByRole("checkbox", { name: "Hacer lo mismo con los demás" }).check();
    await page.setViewportSize({ width: 375, height: 812 });
    await first.getByRole("button", { name: "Reemplazar" }).click({ trial: true });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375);
    await page.setViewportSize({ width: 1280, height: 720 });
    await first.getByRole("button", { name: "Reemplazar" }).click();
    await expect(documents).toHaveCount(4);
    await expect(documents.filter({ hasText: "Listo" })).toHaveCount(4);
    await expect(page.getByRole("dialog")).toHaveCount(0);
  });
});

test("E2E-2d: no se entera de uno que está en una carpeta que no ve", async ({ page, world }) => {
  await world.office();
  await world.hideDocuments("Dirección");
  await logIn(page, await world.member("beto"), world.password);
  await goTo(page, "Documentos");
  await expect(page.getByText("Todavía no hay documentos")).toBeVisible();
  // Ni por el nombre ni por el contenido.
  await choose(page, file(PRICES.name, PRICES.content));
  await expect(row(page, PRICES.name)).toContainText("Listo");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByText("ya está subido")).toHaveCount(0);
});
