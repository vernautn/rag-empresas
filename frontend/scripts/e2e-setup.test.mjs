// Las pruebas de punta a punta no se saltean ni corren contra otra cosa: fallan y dicen qué hacer.
import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { once } from "node:events";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { join } from "node:path";
import { test } from "node:test";

const cli = createRequire(import.meta.url).resolve("@playwright/test/cli");

const run = (env = {}) =>
  new Promise((resolve) => {
    // Con una clave inventada, para que no haga falta tener creado el entorno.
    const keys = { SUPABASE_SECRET_KEY: "inventada", ...env };
    const options = { cwd: join(import.meta.dirname, ".."), env: { ...process.env, ...keys } };
    execFile(process.execPath, [cli, "test"], options, (error, stdout, stderr) =>
      resolve({ failed: Boolean(error), output: stdout + stderr }),
    );
  });

/** Contesta como la API de pruebas, pero sin la IA simulada. */
async function listen(port) {
  const server = createServer((_, response) => response.end('{"environment": "pruebas"}'));
  await once(server.listen(port, "127.0.0.1"), "listening");
  return server;
}

for (const port of [8010, 3010]) {
  test(`si en el ${port} ya contesta otra cosa`, async (t) => {
    const server = await listen(port);
    t.after(() => server.close());

    const { failed, output } = await run();

    assert.ok(failed);
    assert.match(output, new RegExp(`En http://localhost:${port} ya hay algo prendido.*apagá`));
    assert.doesNotMatch(output, /Running|passed|skipped/);
  });
}

test("si la base no está prendida", async () => {
  const server = await listen(0);
  const { port } = server.address();
  await once(server.close(), "close"); // Queda un puerto donde no contesta nadie.

  const { failed, output } = await run({ SUPABASE_URL: `http://127.0.0.1:${port}` });

  assert.ok(failed);
  // Crearla borra lo que haya: antes ofrece prenderla.
  assert.match(output, /La base de pruebas no responde.*npx supabase start.*local_env crear/s);
  assert.doesNotMatch(output, /Running|passed|skipped/);
});

test("si la base es de otra computadora", async () => {
  const { failed, output } = await run({ SUPABASE_URL: "https://base.example.com" });

  assert.ok(failed);
  // Con "Error:", porque Playwright también muestra el código, donde el mensaje está siempre.
  assert.match(output, /Error: SUPABASE_URL tiene que ser de esta computadora/);
  assert.doesNotMatch(output, /Running|passed|skipped/);
});
