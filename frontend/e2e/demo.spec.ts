import { readFileSync } from "node:fs";
import type { Page } from "@playwright/test";
import { createClient } from "@supabase/supabase-js";
import { API, testKeys } from "./environment";
import { ask, goTo, openSource } from "./steps";
import { expect, test } from "./world";

const main = (page: Page) => page.getByRole("main");
const visitors: string[] = [];

/** Entra como cualquiera que llega desde un enlace. */
async function enter(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Probar la demo" }).click();
  await expect(page.getByRole("heading", { name: "¿Qué necesitás saber?" })).toBeVisible();
  await remember(page);
}

/** Para borrarlo al terminar. */
async function remember(page: Page) {
  const id = await page.evaluate(() => {
    const key = Object.keys(localStorage).find((name) => name.endsWith("-auth-token"))!;
    return JSON.parse(localStorage.getItem(key)!).user.id as string;
  });
  visitors.push(id);
}

test.afterAll(async () => {
  const { url, secretKey } = testKeys();
  const { auth } = createClient(url, secretKey, { auth: { persistSession: false } });
  for (const id of visitors) await auth.admin.deleteUser(id);
});

test("E2E-11a: un visitante prueba la demo sin crear una cuenta", async ({ page, world }) => {
  void world; // Comprueba que la IA sea la simulada.
  await enter(page);

  await test.step("Empieza con una pregunta de ejemplo y ve de dónde salió la respuesta", async () => {
    const examples = page.getByRole("list", { name: "Preguntas de ejemplo" });
    await examples.getByRole("button", { name: /vacaciones/ }).click();
    const answer = page.getByRole("article").filter({ hasText: "vacaciones" });
    await expect(answer).toContainText("[IA simulada]");

    const lease = await ask(page, "¿Qué garantía entrega la inquilina?");
    await openSource(page, lease, "Contrato de alquiler.pdf", "garantía de $ 3.700.000");
  });

  await test.step("Mira todo, y no hay con qué cambiarlo", async () => {
    await goTo(page, "Documentos");
    await expect(main(page).getByRole("listitem")).toHaveCount(8);
    await expect(main(page)).toContainText("En la demo podés preguntar sobre ellos");
    await expect(main(page).getByRole("button", { name: "Contratos" })).toBeVisible();
    for (const name of ["Subir", "Reemplazar", "Mover", "Borrar", "Nueva carpeta"]) {
      await expect(main(page).getByRole("button", { name })).toHaveCount(0);
    }

    await goTo(page, "Personas");
    await expect(main(page).getByRole("listitem")).toHaveCount(3);
    await expect(main(page).getByRole("listitem").getByRole("button")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Actividad" })).toHaveCount(0);
  });

  await test.step("Se lleva los vencimientos al calendario", async () => {
    await goTo(page, "Vencimientos");
    const download = page.waitForEvent("download");
    await main(page).getByRole("button", { name: /Agregar los \d+ a mi calendario/ }).click();
    expect(readFileSync(await (await download).path(), "utf8")).toContain("BEGIN:VEVENT");
  });

  await test.step("Al salir vuelve a la pantalla de ingreso", async () => {
    await expect(page.getByText("Visitante de la demo")).toBeVisible();
    await page.getByRole("button", { name: "Salir de la demo" }).click();
    await expect(page.getByRole("button", { name: "Probar la demo" })).toBeVisible();
  });
});

test("E2E-11b: arrastrar un archivo no lo sube, y otro visitante no ve sus chats", async ({
  page,
  browser,
  world,
}) => {
  void world;
  await enter(page);
  await ask(page, "¿Cuánto cuesta la yerba mate?");

  await page.getByRole("main").evaluate((element) => {
    const dataTransfer = new DataTransfer();
    dataTransfer.items.add(new File(["hola"], "ajeno.txt"));
    for (const type of ["dragover", "drop"]) {
      element.dispatchEvent(new DragEvent(type, { dataTransfer, bubbles: true, cancelable: true }));
    }
  });
  await expect(page.getByText("Soltá los archivos")).toHaveCount(0);
  await goTo(page, "Documentos");
  await expect(main(page).getByRole("listitem")).toHaveCount(8);

  const other = await (await browser.newContext()).newPage();
  await enter(other);
  const chat = { name: "¿Cuánto cuesta la yerba mate?", exact: true };
  await expect(other.getByRole("button", chat)).toHaveCount(0);
  await expect(page.getByRole("button", chat)).toBeVisible();
});

test("E2E-11c: si el servidor está dormido, avisa y espera", async ({ page, world }) => {
  void world;
  let asleep = true;
  await page.route(`${API}/**`, (route) => (asleep ? route.abort() : route.continue()));
  await page.goto("/");
  await page.getByRole("button", { name: "Probar la demo" }).click();
  await expect(page.getByRole("status")).toContainText("El servidor estaba dormido");
  asleep = false;
  await expect(page.getByRole("heading", { name: "¿Qué necesitás saber?" })).toBeVisible();
  await remember(page);
});
