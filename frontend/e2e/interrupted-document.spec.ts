import { execFileSync } from "node:child_process";
import { BACKEND, PYTHON } from "./environment";
import { goTo, logIn } from "./steps";
import { expect, PRICES, test } from "./world";

test("un documento que quedó a medio leer dice por qué, y se puede borrar", async ({
  page,
  world,
}) => {
  const email = await world.office();
  await world.stopReading();
  await logIn(page, email, world.password);
  await goTo(page, "Documentos");
  const document = page.getByRole("listitem").filter({ hasText: PRICES.name });
  await expect(document).toContainText("Leyendo…");

  startUp();

  // Sin recargar la página.
  await expect(document).toContainText("No se pudo leer");
  await expect(document).toContainText(
    "Se cortó la lectura porque se reinició el servidor. Borralo y volvé a subirlo.",
  );
  await document.getByRole("button", { name: `Borrar ${PRICES.name}` }).click();
  await document.getByRole("button", { name: "Sí, borrar" }).click();
  await expect(document).toBeHidden();
});

/** Lo que hace la API al arrancar, sin apagar la que usan las demás pruebas. */
function startUp() {
  const code = "from app.documents import fail_interrupted; fail_interrupted()";
  const env = { ...process.env, APP_ENV: "pruebas" };
  execFileSync(PYTHON, ["-c", code], { cwd: BACKEND, env });
}
