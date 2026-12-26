import { execFileSync } from "node:child_process";
import { API, PYTHON } from "./environment";
import { ask, goTo, openSource, signUp, upload } from "./steps";
import { expect, PRICES, test } from "./world";

const PRIVATE = {
  folder: "Dirección",
  name: "Sueldos.csv",
  content: "Persona;Sueldo\nMarta Inventada;987654\n",
};
const ABOUT_SALARY = "¿Cuál es el sueldo de Marta?";

test("E2E-0: de crear la cuenta a compartir la empresa", async ({ page: first, browser, world }) => {
  const page = await test.step("Ana crea su cuenta, confirma el correo y crea la empresa", async () => {
    const page = await signUp(first, world.email("ana"), world.password);
    await page.getByLabel("Nombre de la empresa").fill(world.company);
    await page.getByRole("button", { name: "Crear empresa" }).click();
    return page;
  });

  await test.step("Sube un documento, pregunta y abre la fuente", async () => {
    await goTo(page, "Documentos");
    await upload(page, "Subir documentos", PRICES.name, PRICES.content);
    await goTo(page, "Nuevo chat");
    const answer = await ask(page, "¿Cuánto cuesta el tornillo?");
    await expect(answer).toContainText("Tornillo | 125");
    const source = await openSource(page, answer, PRICES.name, "Tornillo | 125");
    await source.getByRole("button", { name: "Cerrar panel" }).click();
    await expect(source).toBeHidden();
  });

  await test.step("Pide un Excel y lo baja", async () => {
    const answer = await ask(page, "Armame un Excel con los precios");
    await answer.getByRole("button", { name: "Archivo simulado" }).click();
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Descargar en Excel" }).click();
    expect((await download).suggestedFilename()).toBe("Archivo simulado.xlsx");
    expect(readExcel(await (await download).path())).toContainEqual(["Tornillo", "125", PRICES.name]);
  });

  await test.step("Crea una carpeta privada con un documento", async () => {
    await goTo(page, "Documentos");
    await page.getByRole("button", { name: "Nueva carpeta" }).click();
    await page.getByLabel("Nombre").fill(PRIVATE.folder);
    await page.getByRole("radio", { name: "Solo quienes administran la empresa" }).check();
    await page.getByRole("button", { name: "Crear carpeta" }).click();
    await upload(page, `Subir documentos a ${PRIVATE.folder}`, PRIVATE.name, PRIVATE.content);
    // Ella sí lo ve: si no, que Beto no lo vea no probaría nada.
    await goTo(page, "Nuevo chat");
    await expect(await ask(page, ABOUT_SALARY)).toContainText("987654");
  });

  await test.step("Invita a Beto", async () => {
    await goTo(page, "Personas");
    await page.getByLabel("Correo de la persona que querés invitar").fill(world.email("beto"));
    await page.getByRole("button", { name: "Invitar" }).click();
    const invited = page.getByRole("listitem").filter({ hasText: world.email("beto") });
    await expect(invited).toContainText("Todavía no aceptó la invitación");
  });

  await test.step("Beto acepta y no llega a lo privado", async () => {
    const context = await browser.newContext();
    // Todo lo que le manda la API, aunque la pantalla no lo muestre.
    const received: Promise<string>[] = [];
    context.on("response", (response) => {
      if (response.url().startsWith(API)) received.push(response.text());
    });
    const page = await signUp(await context.newPage(), world.email("beto"), world.password);
    await expect(page.getByRole("heading", { name: `Te invitaron a ${world.company}` })).toBeVisible();
    await page.getByRole("button", { name: "Aceptar" }).click();

    const folders = page.waitForResponse(/\/folders$/);
    await goTo(page, "Documentos");
    await folders;
    await expect(page.getByRole("listitem").filter({ hasText: PRICES.name })).toBeVisible();
    await expect(page.getByRole("main")).not.toContainText(PRIVATE.name);
    await expect(page.getByRole("main")).not.toContainText(PRIVATE.folder);

    await goTo(page, "Nuevo chat");
    await expect(await ask(page, ABOUT_SALARY)).toContainText("No encontré eso en los documentos.");
    // Un archivo se arma leyendo los documentos enteros, por otro camino.
    const answer = await ask(page, "Armame un Excel con los sueldos");
    await answer.getByRole("button", { name: "Archivo simulado" }).click();
    const file = page.getByRole("region", { name: "Archivo" }).getByRole("table");
    await expect(file).toContainText("Tornillo");

    const everything = (await Promise.all(received)).join("\n");
    expect(everything).toContain(PRICES.name);
    for (const secret of [PRIVATE.name, PRIVATE.folder, "987654"]) {
      expect(everything).not.toContain(secret);
    }
  });
});

/** Las filas de todas las hojas. Lo abre openpyxl, que ya está instalado para el backend. */
function readExcel(path: string): (string | null)[][] {
  const code =
    "import json, openpyxl, sys;" +
    "book = openpyxl.load_workbook(open(sys.argv[1], 'rb'));" +
    "print(json.dumps([row for sheet in book for row in sheet.values]))";
  return JSON.parse(execFileSync(PYTHON, ["-c", code, path], { encoding: "utf8" }));
}
