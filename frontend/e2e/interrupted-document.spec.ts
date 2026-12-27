import { goTo, logIn } from "./steps";
import { expect, PRICES, startUp, test } from "./world";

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
    "Se cortó la lectura porque se reinició el servidor. Volvé a subirlo.",
  );
  await document.getByRole("button", { name: `Borrar ${PRICES.name}` }).click();
  await document.getByRole("button", { name: "Sí, borrar" }).click();
  await expect(document).toBeHidden();
});
