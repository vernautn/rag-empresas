import { readFile } from "node:fs/promises";
import type { Page } from "@playwright/test";
import { goTo, logIn, upload } from "./steps";
import { expect, test } from "./world";

const DAY = 24 * 60 * 60 * 1000;
/** Dentro de esos días, en Argentina. */
const inDays = (days: number) => new Date(Date.now() + days * DAY - 3 * 60 * 60 * 1000);
const isoDate = (date: Date) => date.toISOString().slice(0, 10);
const shortDate = (date: Date) => isoDate(date).split("-").reverse().join("/");
const longDate = (date: Date) =>
  date.toLocaleDateString("es-AR", {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });

const section = (page: Page, name: string) => page.getByRole("region", { name, exact: true });
const bell = (page: Page) =>
  page.getByRole("navigation", { name: "Secciones" }).getByRole("button", { name: "Vencimientos" });

async function uploadContract(page: Page, ...lines: string[]) {
  await goTo(page, "Documentos");
  await upload(page, "Subir documentos", "contrato.txt", ["Contrato de alquiler.", ...lines].join("\n"));
}

test("E2E-5a: avisa a tiempo y una sola vez", async ({ page, world }) => {
  const email = await world.office();
  await logIn(page, email, world.password);
  const due = inDays(31);
  const phrase = `El alquiler vence el ${shortDate(due)}.`;

  await test.step("La encuentra y muestra la frase", async () => {
    await uploadContract(page, phrase);
    const row = page.getByRole("listitem").filter({ hasText: "contrato.txt" });
    await row.getByText("1 vencimiento, 1 para confirmar").click();
    await expect(row).toContainText(longDate(due));
    await row.getByRole("button", { name: "Ver en Vencimientos" }).click();
    await expect(section(page, "Para confirmar")).toContainText(phrase);
    await page.getByRole("button", { name: "contrato.txt" }).click();
    const panel = page.getByRole("region", { name: "Fuente citada" });
    await expect(panel.getByText(phrase)).toHaveCSS("background-color", "rgb(180, 228, 200)");
    await page.keyboard.press("Escape");
  });

  await test.step("Confirmada, todavía no avisa", async () => {
    await page.getByRole("button", { name: /^Confirmar/ }).click();
    await expect(section(page, "Próximos")).toContainText("Faltan 31 días");
    await expect(section(page, "Para confirmar")).toBeHidden();
    await expect(bell(page)).toHaveText("Vencimientos");
  });

  await test.step("A los 30 días, un aviso", async () => {
    await world.letDaysPass(1);
    await page.reload();
    await expect(bell(page)).toHaveText("Vencimientos1 aviso");
    await bell(page).click();
    await expect(section(page, "Avisos").getByRole("listitem")).toHaveCount(1);
    await expect(section(page, "Avisos")).toContainText("Faltan 30 días");
    await page.getByRole("button", { name: /^Marcar como visto/ }).click();
    await expect(section(page, "Avisos")).toBeHidden();
    await expect(bell(page)).toHaveText("Vencimientos");
  });

  await test.step("No vuelve al recargar ni al ingresar de nuevo", async () => {
    await page.reload();
    await bell(page).click();
    await expect(section(page, "Próximos")).toContainText("Faltan 30 días");
    await expect(section(page, "Avisos")).toBeHidden();
    await page.getByRole("button", { name: "Cerrar sesión" }).click();
    await logIn(page, email, world.password);
    await bell(page).click();
    await expect(section(page, "Próximos")).toContainText("Faltan 30 días");
    await expect(bell(page)).toHaveText("Vencimientos");
  });
});

test("E2E-5b: quien no ve el documento no ve su vencimiento", async ({ page, browser, world }) => {
  await logIn(page, await world.office(), world.password);
  const member = await world.member("dani");
  await uploadContract(page, `El alquiler vence el ${shortDate(inDays(5))}.`);
  await goTo(page, "Vencimientos");
  await page.getByRole("button", { name: /^Confirmar/ }).click();
  await expect(bell(page)).toHaveText("Vencimientos1 aviso");

  const other = await (await browser.newContext()).newPage();
  await logIn(other, member, world.password);
  await expect(bell(other)).toHaveText("Vencimientos1 aviso");
  await bell(other).click();
  // La ve, pero no la puede tocar.
  await expect(section(other, "Avisos").getByRole("button", { name: /^Marcar/ })).toBeVisible();
  await expect(other.getByRole("button", { name: /^(Corregir|Descartar)/ })).toHaveCount(0);

  await world.hideDocuments("Dirección");
  const answered = other.waitForResponse((response) => response.url().endsWith("/dates"));
  await other.reload();
  expect((await (await answered).json()).dates).toEqual([]);
  await expect(bell(other)).toHaveText("Vencimientos");
  await bell(other).click();
  await expect(other.getByRole("heading", { name: "Todavía no hay vencimientos" })).toBeVisible();
  await page.reload();
  await expect(bell(page)).toHaveText("Vencimientos1 aviso");
  await other.context().close();
});

test("E2E-5c: descartada no avisa, y corregida avisa en la nueva", async ({ page, world }) => {
  await logIn(page, await world.office(), world.password);
  const [wrong, soon, right] = [inDays(200), inDays(4), inDays(10)];
  await uploadContract(
    page,
    `La oferta vence el ${shortDate(soon)}.`,
    `El seguro vence el ${shortDate(wrong)}.`,
  );
  await goTo(page, "Vencimientos");
  const pending = section(page, "Para confirmar").getByRole("listitem");
  await expect(pending).toHaveCount(2);
  await expect(bell(page)).toHaveText("Vencimientos");

  const offer = pending.filter({ hasText: "La oferta" });
  await offer.getByRole("button", { name: /^Descartar/ }).click();
  await offer.getByRole("button", { name: "Sí, descartar" }).click();
  await expect(pending).toHaveCount(1);

  await pending.getByRole("button", { name: /^Corregir/ }).click();
  await page.getByLabel("Qué vence").fill("Vence el seguro del local");
  await page.getByLabel("Fecha").fill(isoDate(right));
  await page.getByRole("button", { name: "Guardar y confirmar" }).click();
  await expect(section(page, "Avisos")).toContainText("Vence el seguro del local");
  await expect(section(page, "Avisos")).toContainText(longDate(right));
  await expect(bell(page)).toHaveText("Vencimientos1 aviso");
  await page.reload();
  await expect(bell(page)).toHaveText("Vencimientos1 aviso");

  await test.step("Con menos anticipación, no avisa", async () => {
    await bell(page).click();
    await page.getByLabel("Avisar con").fill("7");
    await page.getByRole("button", { name: "Guardar" }).click();
    await expect(section(page, "Próximos")).toContainText("Faltan 10 días");
    await expect(bell(page)).toHaveText("Vencimientos");
  });
});

test("E2E-10: los confirmados que no vencieron van al calendario", async ({ page, browser, world }) => {
  await logIn(page, await world.office(), world.password);
  const [rent, insurance] = [inDays(40), inDays(90)];
  await uploadContract(
    page,
    `El alquiler vence el ${shortDate(rent)}.`,
    `El seguro vence el ${shortDate(insurance)}.`,
  );
  await goTo(page, "Vencimientos");
  const pending = section(page, "Para confirmar").getByRole("listitem");
  await expect(pending).toHaveCount(2);
  const add = page.getByRole("button", { name: /^Agregar a mi calendario/ });
  await expect(add).toHaveCount(0);

  await pending.filter({ hasText: "El alquiler" }).getByRole("button", { name: /^Confirmar/ }).click();
  await expect(add).toHaveCount(1);
  const one = await save(page, () => add.click());
  expect(one.name).toBe(`vencimiento ${isoDate(rent)}.ics`);
  expect(one.days).toEqual([compact(rent)]);
  await expect(page.getByRole("status").getByText("Se descargó un archivo.")).toBeVisible();

  await pending.getByRole("button", { name: /^Confirmar/ }).click();
  const both = await save(page, () =>
    page.getByRole("button", { name: "Agregar los 2 a mi calendario" }).click(),
  );
  expect(both.name).toBe("vencimientos.ics");
  expect(both.days).toEqual([compact(rent), compact(insurance)]);

  await test.step("También quien solo puede verlos", async () => {
    const other = await (await browser.newContext()).newPage();
    await logIn(other, await world.member("dani"), world.password);
    await goTo(other, "Vencimientos");
    const button = other.getByRole("button", { name: "Agregar los 2 a mi calendario" });
    expect((await save(other, () => button.click())).days).toEqual(both.days);
    await other.context().close();
  });

  await test.step("Los que ya vencieron, no", async () => {
    await world.letDaysPass(41);
    await page.reload();
    await goTo(page, "Vencimientos");
    await expect(section(page, "Avisos")).toContainText("Venció ayer");
    await expect(section(page, "Avisos").getByRole("button", { name: /calendario/ })).toHaveCount(0);
    await expect(section(page, "Próximos")).toContainText("Faltan 49 días");
    await expect(add).toHaveCount(1);
  });
});

const compact = (date: Date) => isoDate(date).replaceAll("-", "");

/** Lo que descarga ese botón: el nombre del archivo y los días de sus eventos. */
async function save(page: Page, click: () => Promise<void>) {
  const started = page.waitForEvent("download");
  await click();
  const download = await started;
  const content = await readFile(await download.path(), "utf8");
  const days = [...content.matchAll(/^DTSTART;VALUE=DATE:(\d{8})\r$/gm)].map(([, day]) => day);
  return { name: download.suggestedFilename(), days };
}
