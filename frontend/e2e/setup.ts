import { connect } from "node:net";
import { API, MAILBOX, testKeys, TURN_ON, WEB } from "./environment";

/** Controles antes de prender nada. Si algo no está, falla: saltearlo parecería que pasó. */
export default async function setup() {
  for (const url of [API, WEB]) {
    if (await isTaken(Number(new URL(url).port))) {
      throw new Error(
        `En ${url} ya hay algo prendido. Estas pruebas prenden su propia API, con la IA simulada, y` +
          " su propia web: apagá lo que está en ese puerto y volvé a correrlas.",
      );
    }
  }
  const { url, secretKey } = testKeys();
  for (const service of [`${url}/rest/v1/plans?select=id`, `${url}/auth/v1/health`, MAILBOX]) {
    const response = await fetch(service, { headers: { apikey: secretKey } }).catch(() => null);
    if (!response?.ok) throw new Error(TURN_ON);
  }
}

function isTaken(port: number): Promise<boolean> {
  return new Promise((resolve) => {
    const socket = connect(port, "localhost", () => {
      socket.destroy();
      resolve(true);
    });
    socket.once("error", () => resolve(false));
  });
}
