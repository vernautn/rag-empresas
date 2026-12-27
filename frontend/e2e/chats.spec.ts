import type { Locator, Page } from "@playwright/test";
import { goTo, logIn, startAsking, upload } from "./steps";
import { expect, test } from "./world";

const STEPS = Array.from({ length: 90 }, (_, number) => `paso${number}`).join(" ");
/** La IA simulada escribe una palabra cada 50 ms: esta respuesta tarda más de 4 segundos. */
const MANUAL = { name: "Manual.csv", content: `Equipo;Encendido\nCaldera;${STEPS}\n` };
const QUESTION = "¿Cómo se prende la caldera?";
const ANSWER = `[IA simulada] Caldera | ${STEPS}`;
const LAST = "paso89";

const field = (page: Page) => page.getByRole("textbox", { name: "Tu pregunta" });
const search = (page: Page) => page.getByRole("searchbox", { name: "Buscar en los chats" });
const chat = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const answerText = (answer: Locator) => answer.getByText("[IA simulada]");

async function start(page: Page, email: string, password: string) {
  await logIn(page, email, password);
  await goTo(page, "Documentos");
  await upload(page, "Subir documentos", MANUAL.name, MANUAL.content);
  await page.getByRole("button", { name: "Nuevo chat" }).click();
}

test("E2E-8a: la respuesta se ve crecer, y recargar a la mitad no la pierde", async ({
  page,
  world,
}) => {
  await start(page, await world.office(), world.password);

  await test.step("El texto crece, y las fuentes van al final", async () => {
    const answer = await startAsking(page, QUESTION);
    await expect(answer).toContainText("paso5 ");
    await expect(answer).not.toContainText(LAST);
    // Un lector de pantalla no lee cada palabra suelta: espera a que esté entera.
    await expect(answer.getByRole("paragraph").filter({ hasText: "paso5" })).toHaveCount(0);
    await expect(answer.getByRole("list", { name: "Fuentes" })).toBeHidden();
    await expect(answer.getByRole("list", { name: "Fuentes" })).toContainText(MANUAL.name);
    await expect(answerText(answer)).toHaveText(ANSWER);
    await expect(answer.getByRole("paragraph").filter({ hasText: LAST })).toBeVisible();
  });

  await test.step("Quien subió a leer lo anterior sigue ahí mientras se escribe", async () => {
    await page.setViewportSize({ width: 1280, height: 420 });
    await field(page).fill("¿Y la caldera del otro piso?");
    await field(page).press("Enter");
    const next = page.getByRole("article").last();
    await expect(next).toContainText("paso3 ");
    const list = page.locator("main .overflow-y-auto");
    await list.hover();
    await page.mouse.wheel(0, -2000);
    await expect.poll(() => list.evaluate((element) => element.scrollTop)).toBe(0);
    await expect(next).toContainText(LAST);
    expect(await list.evaluate((element) => element.scrollTop)).toBe(0);
    await page.setViewportSize({ width: 1280, height: 720 });
  });

  await test.step("Recargar a la mitad: se termina igual y cuenta una sola vez", async () => {
    const question = "¿Quién revisa la caldera?";
    await page.getByRole("button", { name: "Nuevo chat" }).click();
    const answer = await startAsking(page, question);
    await expect(answer).not.toContainText(LAST);
    await expect(async () => {
      await page.reload();
      await expect(chat(page, question)).toBeVisible({ timeout: 2000 });
    }).toPass();
    await chat(page, question).click();
    await expect(answerText(page.getByRole("article"))).toHaveText(ANSWER);
    await goTo(page, "Uso");
    await expect(page.getByRole("listitem").filter({ hasText: "Preguntas" })).toContainText(/^Preguntas3 de/);
  });
});

test("si se corta a la mitad queda lo que llegó, con el error", async ({ page, world }) => {
  await start(page, await world.office(), world.password);
  const lines: object[] = [{ text: "La caldera se " }, { text: "prende" }];
  await page.route("**/questions/stream", (route) =>
    route.fulfill({
      contentType: "application/x-ndjson",
      headers: { "Access-Control-Allow-Origin": "*" },
      body: lines.map((line) => `${JSON.stringify(line)}\n`).join(""),
    }),
  );
  await field(page).fill(QUESTION);
  await field(page).press("Enter");
  const answer = page.getByRole("article");
  await expect(answer).toContainText("La caldera se prende");
  await expect(answer.getByRole("alert")).toContainText("Se cortó la conexión.");

  lines.push({ error: "La IA está saturada" });
  await answer.getByRole("button", { name: "Preguntar de nuevo" }).click();
  await expect(answer.last().getByRole("alert")).toContainText("La IA está saturada");
  await expect(answer.last()).toContainText("La caldera se prende");
});

test("E2E-8c: buscar el chat más viejo y cambiarle el nombre", async ({ page, world }) => {
  const admin = await world.office();
  await world.chats("ana", 120, {
    question: "¿Quién la hace?",
    answer: 'Marta se encarga de la FACTURACIÓN (el 50%) y de "cobrar".',
  });
  await logIn(page, admin, world.password);
  const found = page.getByRole("complementary").getByRole("listitem");
  await expect(chat(page, "Chat 119")).toBeVisible();
  await expect(chat(page, "¿Quién la hace?")).toBeHidden();

  await test.step("Se encuentra aunque no esté en la lista", async () => {
    for (const text of ["facturacion", "50%", '"cobrar"', "(el", "QUIEN"]) {
      await search(page).fill(text);
      await expect(found).toHaveCount(1);
      await expect(found).toContainText("¿Quién la hace?");
    }
    await search(page).fill("facturacion");
    await expect(found).toContainText("…se encarga de la FACTURACIÓN");
    for (const text of ["f%n", "nada de esto"]) {
      await search(page).fill(text);
      await expect(page.getByText(`No hay chats con “${text}”.`)).toBeVisible();
      await expect(found).toHaveCount(0);
    }
  });

  await test.step("Se le cambia el nombre", async () => {
    await search(page).fill("facturacion");
    await found.getByRole("button", { name: /¿Quién la hace/ }).first().click();
    await expect(page.getByRole("article")).toContainText("Marta se encarga");
    const rename = page.getByRole("button", { name: "Renombrar el chat ¿Quién la hace?" });
    const name = page.getByRole("textbox", { name: "Nombre del chat" });
    await rename.click();
    await expect(name).toBeFocused();
    await name.fill("Otro");
    await name.press("Escape");
    await expect(rename).toBeVisible();
    await rename.click();
    await name.fill("  Administración  ");
    await name.press("Enter");
    await expect(found.getByRole("button", { name: /^Administración/ })).toBeFocused();
  });

  await test.step("Al recargar sigue con el nombre nuevo y en su lugar", async () => {
    await page.reload();
    await expect(chat(page, "Chat 119")).toBeVisible();
    await expect(chat(page, "Administración")).toBeHidden();
    await search(page).fill("administracion");
    await expect(found).toHaveCount(1);
    await expect(found).toContainText("Administración");
  });
});
