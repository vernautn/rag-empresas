import { expect, type Locator, type Page } from "@playwright/test";
import { MAILBOX } from "./environment";

/** Crea la cuenta y confirma el correo. Devuelve la pestaña que abre el enlace, ya con la sesión. */
export async function signUp(page: Page, email: string, password: string): Promise<Page> {
  await page.goto("/");
  await page.getByRole("button", { name: "Crear cuenta" }).click();
  await page.getByLabel("Correo").fill(email);
  await page.getByLabel("Contraseña").fill(password);
  await page.getByLabel("Contraseña").press("Enter");
  await expect(page.getByRole("heading", { name: "Confirmá tu correo" })).toBeVisible();

  await page.goto(MAILBOX);
  await page.getByRole("link", { name: email }).click();
  const opened = page.waitForEvent("popup");
  await page.frameLocator("iframe").getByRole("link", { name: "Confirm email address" }).click();
  return opened;
}

export async function logIn(page: Page, email: string, password: string) {
  await page.goto("/");
  await page.getByLabel("Correo").fill(email);
  await page.getByLabel("Contraseña").fill(password);
  await page.getByLabel("Contraseña").press("Enter");
}

export const goTo = (page: Page, section: string) =>
  page
    .getByRole("navigation", { name: "Secciones" })
    .getByRole("button", { name: section })
    .click();

/** Sube un archivo desde Documentos y espera a que esté leído. */
export async function upload(page: Page, button: string, name: string, content: string | Buffer) {
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: button, exact: true }).click();
  await (await chooser).setFiles({ name, mimeType: "text/csv", buffer: Buffer.from(content) });
  await expect(page.getByRole("listitem").filter({ hasText: name })).toContainText("Listo");
}

/** Devuelve la respuesta, cuando ya está entera. */
export async function ask(page: Page, question: string): Promise<Locator> {
  const answer = await startAsking(page, question);
  await expect(answer).not.toContainText("Escribiendo la respuesta…");
  return answer;
}

/** Devuelve la respuesta apenas empieza a escribirse. */
export async function startAsking(page: Page, question: string): Promise<Locator> {
  await page.getByRole("textbox", { name: "Tu pregunta" }).fill(question);
  await page.getByRole("button", { name: "Enviar pregunta" }).click();
  const answer = page.getByRole("article").filter({ hasText: question });
  await expect(answer).toContainText("[IA simulada]");
  return answer;
}

/** Abre una fuente y comprueba que muestra ese texto resaltado. */
export async function openSource(page: Page, answer: Locator, document: string, text: string) {
  await answer.getByRole("button", { name: document }).click();
  const panel = page.getByRole("region", { name: "Fuente citada" });
  await expect(panel.getByRole("heading", { name: document })).toBeVisible();
  const passage = panel.getByText(text);
  await expect(passage).toBeInViewport();
  await expect(passage).toHaveCSS("background-color", "rgb(180, 228, 200)");
  return panel;
}
