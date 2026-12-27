import type { Page, Route } from "@playwright/test";
import { API } from "./environment";
import { ask, goTo, logIn, openSource, upload } from "./steps";
import { expect, test } from "./world";

const FOLDER = "Dirección";
const SALARIES = { name: "Sueldos.csv", content: "Persona;Sueldo\nMarta Inventada;987654\n" };
const ABOUT_SALARY = "¿Cuál es el sueldo de Marta?";
const ABOUT_FILE = "Armame un Excel con los sueldos";
const ABOUT_PRICE = "¿Cuánto cuesta el tornillo?";
const NOTICE = "Usó documentos que ya no podés ver";

test("perder el acceso a una carpeta tapa lo que ya se había respondido", async ({
  page: ana,
  browser,
  world,
}) => {
  const admin = await world.office();
  const member = await world.member("beto");
  const context = await browser.newContext();
  const beto = await context.newPage();
  const answerTo = (question: string) => beto.getByRole("article").filter({ hasText: question });
  const openFile = () =>
    answerTo(ABOUT_FILE).getByRole("button", { name: "Archivo simulado" }).click();
  const reopen = () => beto.getByRole("button", { name: ABOUT_SALARY, exact: true }).click();
  /** El panel del costado muestra el aviso en vez de lo que tenía. */
  const expectPanelNotice = async () => {
    const panel = beto.getByRole("region", { name: "Aviso" });
    await expect(panel.getByRole("alert")).toHaveText(NOTICE);
    await expect(beto.getByRole("region", { name: /Archivo|Fuente citada/ })).toBeHidden();
    await beto.keyboard.press("Escape");
    await expect(panel).toBeHidden();
    // El botón que lo había abierto ya no está.
    await expect(beto.getByRole("textbox", { name: "Tu pregunta" })).toBeFocused();
  };
  const expectNotice = async () => {
    for (const question of [ABOUT_SALARY, ABOUT_FILE]) {
      await expect(answerTo(question)).toHaveText(`${question}${NOTICE}`);
      await expect(answerTo(question).getByRole("button")).toHaveCount(0);
    }
    await expect(answerTo(ABOUT_PRICE)).toContainText("Tornillo | 125");
  };

  await test.step("Ana comparte con Beto una carpeta privada", async () => {
    await logIn(ana, admin, world.password);
    await goTo(ana, "Documentos");
    await ana.getByRole("button", { name: "Nueva carpeta" }).click();
    await ana.getByLabel("Nombre").fill(FOLDER);
    await ana.getByRole("radio", { name: "Solo quienes administran la empresa" }).check();
    await ana.getByRole("checkbox", { name: member }).check();
    await ana.getByRole("button", { name: "Crear carpeta" }).click();
    await upload(ana, `Subir documentos a ${FOLDER}`, SALARIES.name, SALARIES.content);
  });

  await test.step("Beto pregunta y arma un archivo", async () => {
    await logIn(beto, member, world.password);
    await expect(await ask(beto, ABOUT_SALARY)).toContainText("987654");
    await expect(await ask(beto, ABOUT_PRICE)).toContainText("Tornillo | 125");
    await ask(beto, ABOUT_FILE);
    await openFile();
    await expect(beto.getByRole("region", { name: "Archivo" })).toContainText("987654");
  });

  await setAccess(ana, member, false);
  // Todo lo que le manda la API desde acá, aunque la pantalla no lo muestre.
  const received: Promise<string>[] = [];
  context.on("response", (response) => {
    if (response.url().startsWith(API)) received.push(response.text());
  });

  await test.step("Con el archivo todavía abierto, aprieta descargar", async () => {
    await beto.getByRole("button", { name: "Descargar en Excel" }).click();
    await expectPanelNotice();
    await expectNotice();
  });

  await test.step("Al volver al chat ve el aviso, también en el celular", async () => {
    await beto.reload();
    // Al aparecer, la app decide si muestra la barra lateral según el ancho.
    await expect(beto.getByRole("textbox", { name: "Tu pregunta" })).toBeVisible();
    await beto.setViewportSize({ width: 375, height: 812 });
    await reopen(); // La barra lateral se cierra sola.
    await expectNotice();
    const notice = answerTo(ABOUT_SALARY).getByText(NOTICE);
    await notice.click({ trial: true }); // Está a la vista y nada lo tapa.
    await expect(notice).toBeInViewport({ ratio: 1 });
    expect(await beto.evaluate(() => document.documentElement.scrollWidth)).toBe(375);
    await beto.setViewportSize({ width: 1280, height: 720 });
    await beto.getByRole("button", { name: "Mostrar barra lateral" }).click();

    const everything = (await Promise.all(received)).join("\n");
    expect(everything).toContain("Tornillo | 125");
    for (const secret of ["987654", SALARIES.name, "Archivo simulado"]) {
      expect(everything).not.toContain(secret);
    }
  });

  await test.step("Con el acceso de vuelta, ve todo sin recargar la página", async () => {
    await setAccess(ana, member, true);
    await reopen();
    await expect(answerTo(ABOUT_SALARY)).toContainText("987654");
    await openFile();
    const download = beto.waitForEvent("download");
    await beto.getByRole("button", { name: "Descargar en Excel" }).click();
    expect((await download).suggestedFilename()).toBe("Archivo simulado.xlsx");
    await beto.getByRole("button", { name: "Cerrar panel" }).click();
    await expect(beto.getByRole("region", { name: "Archivo" })).toBeHidden();
  });

  await test.step("Si lo pierde con el chat abierto, se entera al abrir el archivo", async () => {
    await setAccess(ana, member, false);
    await openFile();
    await expectPanelNotice();
    await expectNotice();
  });

  await test.step("Si lo pierde con una fuente abierta, se entera al seguir preguntando", async () => {
    await setAccess(ana, member, true);
    await reopen();
    await openSource(beto, answerTo(ABOUT_SALARY), SALARIES.name, "Marta Inventada | 987654");
    await setAccess(ana, member, false);
    await expect(await ask(beto, "¿Y cuánto cobra Juan?")).toContainText("No encontré eso");
    await expectPanelNotice();
    await expectNotice();
  });
});

test("una lectura del chat que llega tarde no destapa lo que ya se ocultó", async ({
  page,
  world,
}) => {
  await logIn(page, await world.office(), world.password);
  const answer = await ask(page, ABOUT_PRICE);
  await expect(answer).toContainText("Tornillo | 125");
  const reopen = () => page.getByRole("button", { name: ABOUT_PRICE, exact: true }).click();

  // La primera lectura sale cuando todavía se podía ver; la segunda, cuando ya no.
  await page.route(CHAT, async (route) => route.fulfill(await withoutAccess(route)));
  const late = await hold(page, CHAT); // La última que se agrega es la que atiende primero.
  await reopen();
  await late.taken;
  await reopen();
  await expect(answer).toHaveText(`${ABOUT_PRICE}${NOTICE}`);

  await late.release();
  await expect(answer).toHaveText(`${ABOUT_PRICE}${NOTICE}`);
});

test("si la última lectura del chat falla, vale la anterior que ya lo ocultó", async ({
  page,
  world,
}) => {
  await logIn(page, await world.office(), world.password);
  const answer = await ask(page, ABOUT_PRICE);
  await expect(answer).toContainText("Tornillo | 125");
  const reopen = () => page.getByRole("button", { name: ABOUT_PRICE, exact: true }).click();

  await page.route(CHAT, (route) => route.abort());
  const previous = await hold(page, CHAT, withoutAccess);
  await reopen();
  await previous.taken;
  const failed = page.waitForEvent("requestfailed");
  await reopen();
  await failed;

  await previous.release();
  await expect(answer).toHaveText(`${ABOUT_PRICE}${NOTICE}`);
});

test("una respuesta de antes de perder el acceso, que llega tarde, también se oculta", async ({
  page,
  world,
}) => {
  await logIn(page, await world.office(), world.password);
  const first = await ask(page, ABOUT_PRICE);
  const question = "¿Y cuánto cuesta la tuerca?";

  const late = await hold(page, /\/questions\/stream$/);
  await page.getByRole("textbox", { name: "Tu pregunta" }).fill(question);
  await page.getByRole("button", { name: "Enviar pregunta" }).click();
  await late.taken; // La contestó cuando todavía se podía ver.
  await page.route(CHAT, async (route) => route.fulfill(await withoutAccess(route)));
  await page.getByRole("button", { name: ABOUT_PRICE, exact: true }).click();
  await expect(first).toHaveText(`${ABOUT_PRICE}${NOTICE}`);

  await late.release();
  const second = page.getByRole("article").filter({ hasText: question });
  await expect(second).toHaveText(`${question}${NOTICE}`);
});

test("un archivo que falló no tapa al que se abrió después", async ({ page, world }) => {
  await logIn(page, await world.office(), world.password);
  const broken = await ask(page, "Armame un Excel con los precios");
  const good = await ask(page, "Armame un Word con los precios");
  const open = (answer: typeof good) =>
    answer.getByRole("button", { name: "Archivo simulado" }).click();

  await page.route(/\/preview$/, (route) => route.abort(), { times: 1 });
  const chat = await hold(page, CHAT);
  await open(broken);
  await chat.taken; // Falló, y está volviendo a leer el chat.
  await open(good);
  const panel = page.getByRole("region", { name: "Archivo" });
  await expect(panel).toContainText("Tornillo | 125");

  await chat.release();
  await expect(panel).toContainText("Tornillo | 125");
});

const CHAT = /\/conversations\/[^/]+$/;

const asItIs = async (route: Route) => ({ response: await route.fetch() });

/** Lo que contestaría el servidor si esa persona ya no pudiera ver nada de lo que usó el chat. */
async function withoutAccess(route: Route) {
  const response = await route.fetch();
  const hidden = { answer: "", sources: [], file: null, hidden: true };
  const exchanges: object[] = await response.json();
  return { response, json: exchanges.map((exchange) => ({ ...exchange, ...hidden })) };
}

/** Retiene el próximo pedido a esa dirección, con lo que el servidor contestó en ese momento. */
async function hold(page: Page, url: RegExp, answer: typeof withoutAccess | typeof asItIs = asItIs) {
  const taken = Promise.withResolvers<void>();
  const held = Promise.withResolvers<void>();
  const delivered = Promise.withResolvers<void>();
  let holding = false;
  // Sin `times`: al gastarse la última ruta, Playwright suelta las que todavía están retenidas.
  await page.route(url, async (route) => {
    if (holding) return route.fallback();
    holding = true;
    const answered = await answer(route);
    taken.resolve();
    await held.promise;
    await route.fulfill(answered);
    await (await route.request().response())?.finished();
    delivered.resolve();
  });
  /** La suelta y espera a que la pantalla haya cambiado, si es que iba a cambiar. */
  const release = async () => {
    held.resolve();
    await delivered.promise;
    await page.evaluate(
      () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
    );
  };
  return { taken: taken.promise, release };
}

/** Desde la pantalla de Documentos, con la carpeta abierta. */
async function setAccess(admin: Page, member: string, sees: boolean) {
  await admin.getByRole("button", { name: "Editar carpeta" }).click();
  await admin.getByRole("checkbox", { name: member }).setChecked(sees);
  await admin.getByRole("button", { name: "Guardar" }).click();
  const who = sees ? "administran la empresa y una persona más." : "administran la empresa.";
  await expect(admin.getByText(`La ven ${sees ? "" : "solo "}quienes ${who}`)).toBeVisible();
}
