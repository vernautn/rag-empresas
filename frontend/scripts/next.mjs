// Corre Next en un entorno: node scripts/next.mjs pruebas dev -p 3010
// Un script, porque las variables se definen distinto en cada consola.
import { existsSync } from "node:fs";
import { createRequire } from "node:module";

const [environment, ...args] = process.argv.slice(2);
const { APP_ENV } = process.env;

function stop(message) {
  console.error(message);
  process.exit(1);
}

// Si quien lo corre ya eligió un entorno, no se lo cambia por otro sin avisar.
if (APP_ENV && APP_ENV !== environment) {
  stop(`Este comando es para "${environment}", pero APP_ENV dice "${APP_ENV}".`);
}
process.env.APP_ENV = environment;

if (environment === "pruebas") {
  if (!existsSync(".env.pruebas")) {
    stop("Falta frontend/.env.pruebas. Lo escribe el comando que crea el entorno: ver docs/desarrollo.md.");
  }
  // Lo que ya está definido al arrancar le gana a .env.local, que apunta a producción.
  process.loadEnvFile(".env.pruebas");
}

// En este mismo proceso, para que al cortarlo no quede Next prendido por su cuenta.
const require = createRequire(import.meta.url);
const next = require.resolve("next/dist/bin/next");
process.argv = [process.execPath, next, ...args];
require(next);
