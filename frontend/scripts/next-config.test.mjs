// En pruebas, la web no puede tomar nada de .env.local, que apunta a producción.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { copyFileSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

const TEST_KEYS = {
  NEXT_PUBLIC_SUPABASE_URL: "http://127.0.0.1:54321",
  NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: "publica-de-pruebas",
  NEXT_PUBLIC_API_URL: "http://localhost:8010",
};
const REAL_KEYS = {
  NEXT_PUBLIC_SUPABASE_URL: "https://inventado.supabase.co",
  NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: "publica-verdadera",
  NEXT_PUBLIC_API_URL: "http://localhost:8000",
};

/** Compila una carpeta sin páginas: solo llega a quejarse de eso si la configuración pasó. */
function build(
  t,
  { testKeys = TEST_KEYS, realKeys = REAL_KEYS, env = {}, environment = "pruebas" },
) {
  const folder = mkdtempSync(join(tmpdir(), "next-config-"));
  t.after(() => rmSync(folder, { recursive: true, force: true }));
  const write = (name, keys) =>
    writeFileSync(join(folder, name), Object.entries(keys).map((pair) => pair.join("=")).join("\n"));
  write(".env.pruebas", testKeys);
  write(".env.local", realKeys);
  copyFileSync(join(import.meta.dirname, "..", "next.config.ts"), join(folder, "next.config.ts"));

  const inherited = Object.entries(process.env).filter(
    ([name]) => !/^(APP_ENV|NEXT_|VERCEL)/.test(name),
  );
  const script = join(import.meta.dirname, "next.mjs");
  const { stdout, stderr } = spawnSync(process.execPath, [script, environment, "build"], {
    cwd: folder,
    encoding: "utf8",
    env: { ...Object.fromEntries(inherited), NEXT_TELEMETRY_DISABLED: "1", ...env },
  });
  return stdout + stderr;
}

const PASSED = /Couldn't find any `pages` or `app` directory/;

test("con todo en .env.pruebas, arranca", (t) => {
  assert.match(build(t, {}), PASSED);
});

for (const name of [...Object.keys(TEST_KEYS), "NEXT_PUBLIC_DE_MANANA"]) {
  test(`si falta ${name}, no usa la verdadera`, (t) => {
    const testKeys = { ...TEST_KEYS };
    delete testKeys[name];
    const output = build(t, { testKeys, realKeys: { ...REAL_KEYS, [name]: "de-produccion" } });

    assert.doesNotMatch(output, PASSED);
    assert.match(output, new RegExp(`${name} tiene que salir de frontend/\\.env\\.pruebas`));
    assert.doesNotMatch(output, /de-produccion/);
  });
}

test("tampoco usa una que venga de la consola", (t) => {
  const output = build(t, { env: { NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: "de-produccion" } });

  assert.doesNotMatch(output, PASSED);
  assert.match(output, /NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY/);
});

test("aunque estén en .env.pruebas, las direcciones tienen que ser de esta computadora", (t) => {
  for (const [name, url] of [
    ["NEXT_PUBLIC_SUPABASE_URL", "https://inventado.supabase.co"],
    ["NEXT_PUBLIC_API_URL", "http://localhost:8000"],
  ]) {
    const output = build(t, { testKeys: { ...TEST_KEYS, [name]: url } });
    assert.doesNotMatch(output, PASSED);
    assert.match(output, new RegExp(name));
  }
});

test("publicada en Vercel, no compila si falta una dirección", (t) => {
  const published = { environment: "produccion", env: { VERCEL: "1" } };
  assert.match(build(t, published), PASSED);
  for (const name of Object.keys(REAL_KEYS)) {
    const realKeys = { ...REAL_KEYS };
    delete realKeys[name];
    const output = build(t, { ...published, realKeys });
    assert.doesNotMatch(output, PASSED);
    assert.match(output, new RegExp(`Falta ${name} en Vercel`));
  }
});
