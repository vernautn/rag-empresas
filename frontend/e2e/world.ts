import { randomBytes } from "node:crypto";
import { test as base, expect } from "@playwright/test";
import { createClient } from "@supabase/supabase-js";
import { API, MAILBOX, testKeys } from "./environment";

export const PRICES = {
  name: "Lista de precios.csv",
  content: "Producto;Precio\nTornillo;125\nTuerca;90\n",
};

/** Cada prueba tiene el suyo, y al terminar se borra todo aunque haya fallado. */
export const test = base.extend<{ world: World }>({
  world: async ({}, provide) => {
    // Antes de subir nada: con la IA verdadera se gastaría cupo.
    const environment = await (await fetch(`${API}/environment`)).json();
    expect(environment).toEqual({ environment: "pruebas", simulated_ai: true });
    const world = new World();
    await provide(world);
    await world.clean();
  },
});
export { expect };

export class World {
  /** Va en cada correo y empresa: no se cruza con otros datos y sirve para encontrar qué borrar. */
  readonly tag = `e2e-${randomBytes(6).toString("hex")}`;
  readonly password = `${randomBytes(8).toString("hex")}a1`;
  readonly company = `Empresa ${this.tag}`;
  private readonly admin = connect();

  email = (name: string) => `${name}.${this.tag}@example.com`;

  /** Una empresa con la lista de precios ya leída. Devuelve el correo de quien la administra. */
  async office(): Promise<string> {
    const email = this.email("ana");
    const { password } = this;
    await this.admin.auth.admin.createUser({ email, password, email_confirm: true });
    const { data } = await connect().auth.signInWithPassword({ email, password });

    const send = async (path: string, init?: RequestInit) => {
      const headers = { ...init?.headers, Authorization: `Bearer ${data.session?.access_token}` };
      const response = await fetch(`${API}/companies${path}`, { ...init, headers });
      expect(response.ok, `${path}: ${response.status}`).toBe(true);
      return response.json();
    };
    const company = await send("", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: this.company }),
    });
    const body = new FormData();
    body.append("file", new Blob([PRICES.content]), PRICES.name);
    await send(`/${company.id}/documents`, { method: "POST", body });
    await expect
      .poll(async () => (await send(`/${company.id}/documents`))[0].status)
      .toBe("ready");
    return email;
  }

  /** Suma a alguien a esa empresa, sin pasar por la invitación. Devuelve su correo. */
  async member(name: string): Promise<string> {
    const email = this.email(name);
    const account = { email, password: this.password, email_confirm: true };
    const { data } = await this.admin.auth.admin.createUser(account);
    const member = { company_id: await this.companyId(), user_id: data.user?.id };
    await this.admin.from("company_members").insert(member).throwOnError();
    return email;
  }

  /** Deja sus documentos como si la API se hubiera cortado mientras los leía. */
  async stopReading() {
    const documents = this.admin.from("documents").update({ status: "processing" });
    await documents.eq("company_id", await this.companyId()).throwOnError();
  }

  private async companyId(): Promise<string> {
    const companies = this.admin.from("companies").select("id").eq("name", this.company);
    return (await companies.single().throwOnError()).data.id;
  }

  async clean() {
    const { admin, tag } = this;
    const mine = `%${tag}%`;
    const { data: companies } = await admin
      .from("companies")
      .select("id")
      .like("name", mine)
      .throwOnError();
    const files = admin.storage.from("documents").throwOnError();
    for (const { id } of companies) {
      const { data: stored } = await files.list(id);
      if (stored?.length) await files.remove(stored.map(({ name }) => `${id}/${name}`));
    }
    await admin.from("companies").delete().like("name", mine).throwOnError();

    const { data } = await admin.auth.admin.listUsers({ perPage: 1000 });
    for (const { id, email } of data.users) {
      if (email?.includes(tag)) await admin.auth.admin.deleteUser(id);
    }
    await fetch(`${MAILBOX}/api/v1/search?query=${tag}`, { method: "DELETE" });
  }
}

function connect() {
  const { url, secretKey } = testKeys();
  return createClient(url, secretKey, {
    auth: { persistSession: false, autoRefreshToken: false, throwOnError: true },
  });
}
