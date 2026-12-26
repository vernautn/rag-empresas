import type { Page } from "@playwright/test";
import { goTo, logIn, upload } from "./steps";
import { expect, test } from "./world";

const FOLDER = "Dirección";
const SALARIES = { name: "Sueldos.csv", content: "Persona;Sueldo\nMarta Inventada;987654\n" };

const section = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Secciones" }).getByRole("button", { name });
const main = (page: Page) => page.getByRole("main");
const row = (page: Page, email: string) => main(page).getByRole("listitem").filter({ hasText: email });

test("E2E-3a: el rol de administrador se da y se saca", async ({ page: ana, browser, world }) => {
  const admin = await world.office();
  const member = await world.member("beto");
  const beto = await (await browser.newContext()).newPage();

  await test.step("Con una sola persona a cargo, no puede dejar de serlo", async () => {
    await logIn(ana, admin, world.password);
    await goTo(ana, "Documentos");
    await ana.getByRole("button", { name: "Nueva carpeta" }).click();
    await ana.getByLabel("Nombre").fill(FOLDER);
    await ana.getByRole("radio", { name: "Solo quienes administran la empresa" }).check();
    await ana.getByRole("button", { name: "Crear carpeta" }).click();
    await upload(ana, `Subir documentos a ${FOLDER}`, SALARIES.name, SALARIES.content);

    await goTo(ana, "Personas");
    for (const name of ["Dejar de administrar", "Salir de la empresa"]) {
      await expect(row(ana, admin).getByRole("button", { name })).toBeDisabled();
    }
    await expect(row(ana, admin)).toContainText("Sos la única persona que administra la empresa.");
  });

  await test.step("Ana hace administrador a Beto, que pasa a ver lo privado", async () => {
    await logIn(beto, member, world.password);
    await goTo(beto, "Documentos");
    await expect(main(beto)).toContainText("Lista de precios.csv");
    await expect(main(beto)).not.toContainText(FOLDER);

    await row(ana, member).getByRole("button", { name: "Hacer administrador" }).click();
    await expect(row(ana, member)).toContainText("Va a poder ver todas las carpetas privadas.");
    await ana.getByRole("button", { name: "Sí, hacer administrador" }).click();
    await expect(row(ana, member)).toContainText("Administra la empresa");

    // Se entera al volver a la pestaña, sin recargarla.
    await comeBack(beto);
    await expect(beto.getByRole("status")).toContainText(`Ahora administrás ${world.company}.`);
    await expect(section(beto, "Actividad")).toBeVisible();
    await goTo(beto, "Documentos");
    await expect(main(beto)).toContainText(SALARIES.name);
  });

  await test.step("Beto le saca el rol a Ana, que tenía la app abierta", async () => {
    await goTo(ana, "Documentos");
    await expect(main(ana)).toContainText(SALARIES.name);
    await goTo(ana, "Personas");
    await goTo(beto, "Personas");
    await row(beto, admin).getByRole("button", { name: "Quitar como administrador" }).click();
    await beto.getByRole("button", { name: "Sí, quitar como administrador" }).click();
    await expect(row(beto, admin)).toContainText("Miembro");

    // Lo primero que intenta ya no puede, y la app se lo explica.
    await row(ana, member).getByRole("button", { name: "Quitar de la empresa" }).click();
    await ana.getByRole("button", { name: "Sí, quitar de la empresa" }).click();
    await expect(ana.getByRole("status")).toContainText(`Ya no administrás ${world.company}.`);
    await expect(section(ana, "Personas")).toBeVisible();
    await expect(section(ana, "Actividad")).toHaveCount(0);
    await goTo(ana, "Documentos");
    await expect(main(ana)).toContainText("Lista de precios.csv");
    await expect(main(ana)).not.toContainText(FOLDER);
    await expect(main(ana)).not.toContainText(SALARIES.name);
  });

  await test.step("Ana se va por su cuenta, y queda todo anotado", async () => {
    await goTo(ana, "Personas");
    await row(ana, admin).getByRole("button", { name: "Salir de la empresa" }).click();
    await ana.getByRole("button", { name: "Sí, salir de la empresa" }).click();
    await expect(ana.getByRole("status")).toContainText(`Ya no sos parte de ${world.company}.`);
    await expect(ana.getByLabel("Nombre de la empresa")).toBeVisible();

    await goTo(beto, "Actividad");
    await expect(main(beto).getByRole("listitem").filter({ hasNotText: "subió" })).toContainText([
      `${admin} salió de la empresa`,
      `${member} quitó como administrador a ${admin}`,
      `${admin} hizo administrador a ${member}`,
      `${admin} creó la empresa`,
    ]);
  });
});

test("E2E-3b: si dos se sacan el rol a la vez, queda uno", async ({ page: ana, browser, world }) => {
  const admin = await world.office();
  const other = await world.member("beto", "admin");
  const beto = await (await browser.newContext()).newPage();
  const people: [Page, string, string][] = [
    [ana, admin, other],
    [beto, other, admin],
  ];
  for (const [page, own, theirs] of people) {
    await logIn(page, own, world.password);
    await goTo(page, "Personas");
    await row(page, theirs).getByRole("button", { name: "Quitar como administrador" }).click();
  }
  await Promise.all(
    people.map(([page]) => page.getByRole("button", { name: "Sí, quitar como administrador" }).click()),
  );
  const notice = `Ya no administrás ${world.company}.`;
  await expect
    .poll(async () => {
      await Promise.all(people.map(([page]) => comeBack(page)));
      const texts = await Promise.all(
        people.map(([page]) => page.getByRole("status").textContent()),
      );
      return texts.filter((text) => text?.includes(notice)).length;
    })
    .toBe(1);
  // La otra persona sigue a cargo.
  const [left] = (await section(ana, "Actividad").count()) ? [ana] : [beto];
  await goTo(left, "Personas");
  await expect(main(left).getByText(/^Administra la empresa/)).toHaveCount(1);
  await expect(main(left)).toContainText("Sos la única persona que administra la empresa.");
});

/** Como si volviera a esta pestaña después de estar en otra. */
const comeBack = (page: Page) =>
  page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
