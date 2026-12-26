import { defineConfig } from "@playwright/test";
import { API, BACKEND, PYTHON, WEB } from "./e2e/environment";

export default defineConfig({
  testDir: "e2e",
  globalSetup: "./e2e/setup.ts",
  workers: 1, // Una por vez: la app de pruebas corre en la misma computadora que el navegador.
  forbidOnly: Boolean(process.env.CI), // Un test.only olvidado saltearía los demás sin avisar.
  timeout: 90_000,
  expect: { timeout: 15_000 },
  reporter: "list",
  use: {
    baseURL: WEB,
    screenshot: "only-on-failure",
    // Sin copiar la página, que guardaría también los pedidos, con la sesión. Quedan la película y,
    // de cada paso, lo que se hizo y el texto de la pantalla. Ahí están la contraseña y el enlace
    // para confirmar el correo: la cuenta es inventada y se borra al terminar.
    trace: { mode: "retain-on-failure", snapshots: { dom: false, aria: true } },
  },
  projects: [
    {
      name: "chromium",
      use: { browserName: "chromium" },
      // Acá y no arriba, para que se prendan después de los controles de setup.ts.
      webServer: [
        {
          name: "API",
          command: `"${PYTHON}" scripts/serve.py pruebas`,
          cwd: BACKEND,
          env: { SIMULATED_AI: "true" },
          url: `${API}/environment`,
          reuseExistingServer: false,
        },
        {
          name: "web",
          command: "npm run build:pruebas && npm run start:pruebas",
          url: WEB,
          timeout: 180_000,
          reuseExistingServer: false,
        },
      ],
    },
  ],
});
