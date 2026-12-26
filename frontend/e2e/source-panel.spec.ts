import { ask, logIn, openSource } from "./steps";
import { expect, PRICES, test } from "./world";

const PRICE = "Tornillo | 125";

test.describe("en el celular", () => {
  test.use({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true });

  test("ingresar, preguntar y abrir la fuente", async ({ page, world }) => {
    await logIn(page, await world.office(), world.password);
    const answer = await ask(page, "¿Cuánto cuesta el tornillo?");
    await expect(answer).toContainText(PRICE);

    const source = await openSource(page, answer, PRICES.name, PRICE);
    // Tapa toda la pantalla, y nada queda más ancho que ella.
    await expect.poll(() => source.boundingBox()).toEqual({ x: 0, y: 0, width: 375, height: 812 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375);

    await source.getByRole("button", { name: "Cerrar panel" }).click();
    await expect(source).toBeHidden();
    await expect(answer).toBeInViewport();
  });
});

test.describe("en una pantalla donde no entra todo", () => {
  test.use({ viewport: { width: 1100, height: 800 } });

  test("la barra lateral se esconde para dar lugar a la fuente, y después vuelve", async ({
    page,
    world,
  }) => {
    await logIn(page, await world.office(), world.password);
    const answer = await ask(page, "¿Cuánto cuesta el tornillo?");
    // Este botón está solo cuando la barra no se ve.
    const reveal = page.getByRole("button", { name: "Mostrar barra lateral" });
    await expect(reveal).toBeHidden();

    let source = await openSource(page, answer, PRICES.name, PRICE);
    await expect(reveal).toBeVisible();
    await source.getByRole("button", { name: "Cerrar panel" }).click();
    await expect(reveal).toBeHidden();

    // Si la escondió la persona, queda como la dejó.
    await page.getByRole("button", { name: "Ocultar barra lateral" }).click();
    source = await openSource(page, answer, PRICES.name, PRICE);
    await source.getByRole("button", { name: "Cerrar panel" }).click();
    await expect(source).toBeHidden();
    await expect(reveal).toBeVisible();
  });

  test("si después la ventana se achica, la barra no vuelve a taparla", async ({ page, world }) => {
    await logIn(page, await world.office(), world.password);
    const answer = await ask(page, "¿Cuánto cuesta el tornillo?");
    const source = await openSource(page, answer, PRICES.name, PRICE);

    await page.setViewportSize({ width: 800, height: 1100 }); // Una tablet que se gira.
    await source.getByRole("button", { name: "Cerrar panel" }).click();
    await expect(source).toBeHidden();
    await expect(page.getByRole("button", { name: "Mostrar barra lateral" })).toBeVisible();
  });
});
