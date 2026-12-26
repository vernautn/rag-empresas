import { goTo, logIn, upload } from "./steps";
import { expect, PRICES, test } from "./world";

const FOLDER = "Privada";
const TIMES = { name: "Horarios.csv", content: "Día;Horario\nLunes;9 a 18\n" };

test("E2E-4: queda anotado quién hizo qué, aunque después se borre", async ({
  page: ana,
  browser,
  world,
}) => {
  const admin = await world.office();
  const { email: guest } = await world.account("caro");
  const caro = await (await browser.newContext()).newPage();
  const sections = caro.getByRole("navigation", { name: "Secciones" });

  await test.step("Ana invita a Caro, que entra y sube un documento", async () => {
    await logIn(ana, admin, world.password);
    await goTo(ana, "Personas");
    await ana.getByLabel("Correo de la persona que querés invitar").fill(guest);
    await ana.getByRole("button", { name: "Invitar" }).click();
    await expect(ana.getByText(`Avisale a ${guest}`)).toBeVisible();

    await logIn(caro, guest, world.password);
    await caro.getByRole("button", { name: "Aceptar" }).click();
    await goTo(caro, "Documentos");
    await upload(caro, "Subir documentos", TIMES.name, TIMES.content);
    // No administra la empresa.
    await expect(sections.getByRole("button", { name: "Personas" })).toBeVisible();
    await expect(sections.getByRole("button", { name: "Actividad" })).toHaveCount(0);
  });

  await test.step("Ana lo mueve a una carpeta, lo borra y saca a Caro", async () => {
    await goTo(ana, "Documentos");
    await ana.getByRole("button", { name: "Nueva carpeta" }).click();
    await ana.getByLabel("Nombre").fill(FOLDER);
    await ana.getByRole("button", { name: "Crear carpeta" }).click();
    await ana.getByRole("button", { name: "Todos", exact: true }).click();
    const row = ana.getByRole("listitem").filter({ hasText: TIMES.name });
    await row.getByRole("button", { name: "Mover" }).click();
    await row.getByLabel("Carpeta").selectOption(FOLDER);
    await row.getByRole("button", { name: "Mover", exact: true }).click();
    await expect(row).toContainText(FOLDER);
    await row.getByRole("button", { name: "Borrar" }).click();
    await row.getByRole("button", { name: "Sí, borrar" }).click();
    await expect(row).toHaveCount(0);

    await goTo(ana, "Personas");
    await ana.getByRole("button", { name: `Quitar de la empresa a ${guest}` }).click();
    await ana.getByRole("button", { name: "Sí, quitar de la empresa" }).click();
    await expect(ana.getByText(guest)).toHaveCount(0);
  });

  const lines = ana.getByRole("main").getByRole("listitem");
  const uploaded = `${guest} subió ${TIMES.name}`;
  const removed = `${admin} quitó a ${guest}`;
  const entered = `${guest} entró a la empresa`;

  await test.step("Está todo, una sola vez y del más nuevo al más viejo", async () => {
    await goTo(ana, "Actividad");
    await expect(lines).toContainText([
      removed,
      `${admin} borró ${TIMES.name} de ${FOLDER}`,
      `${admin} movió ${TIMES.name} de Sin carpeta a ${FOLDER}`,
      uploaded,
      entered,
      `${admin} subió ${PRICES.name}`,
      `${admin} creó la empresa`,
    ]);
  });

  await test.step("Se puede ver solo lo de una persona, o solo un tipo de cosa", async () => {
    await ana.getByLabel("Persona").selectOption(guest);
    await expect(lines).toContainText([removed, uploaded, entered]);
    await ana.getByLabel("Qué pasó").selectOption("Documentos subidos");
    await expect(lines).toContainText([uploaded]);
    await ana.getByLabel("Qué pasó").selectOption("Documentos borrados");
    await expect(ana.getByText("No hay nada con esos filtros.")).toBeVisible();
    await expect(lines).toHaveCount(0);
  });
});
