import { execFileSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { test as base, expect } from "@playwright/test";
import { createClient } from "@supabase/supabase-js";
import { API, BACKEND, MAILBOX, PYTHON, sql, testKeys } from "./environment";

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
    const { email } = await this.account("ana");
    const { password } = this;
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

  /** Una cuenta con el correo confirmado, sin ninguna empresa. */
  async account(name: string): Promise<{ id: string; email: string }> {
    const email = this.email(name);
    const account = { email, password: this.password, email_confirm: true };
    const { data } = await this.admin.auth.admin.createUser(account);
    return { id: data.user!.id, email };
  }

  /** Suma a alguien a esa empresa, sin pasar por la invitación. Devuelve su correo. */
  async member(name: string, role: "member" | "admin" = "member"): Promise<string> {
    const { id, email } = await this.account(name);
    const values = `'${await this.companyId()}', '${id}', '${role}'`;
    sql(`insert into public.company_members (company_id, user_id, role) values (${values})`);
    return email;
  }

  /** Deja sus documentos como si la API se hubiera cortado mientras los leía. */
  async stopReading() {
    const documents = this.admin.from("documents").update({ status: "processing" });
    await documents.eq("company_id", await this.companyId()).throwOnError();
  }

  /** Como si la API se hubiera cortado mientras leía una versión nueva de cada documento. */
  async interruptReplacement() {
    sql(`insert into public.documents
      (company_id, uploaded_by, filename, mime_type, size_bytes, storage_path, status, replaces)
      select company_id, uploaded_by, filename, mime_type, size_bytes, storage_path || '.nuevo',
        'processing', id
      from public.documents where company_id = '${await this.companyId()}'`);
  }

  /** Pasa sus documentos a una carpeta nueva, que ven solo los administradores. */
  async hideDocuments(folder: string) {
    const company = await this.companyId();
    sql(`with folder as (
        insert into public.folders (company_id, name, restricted)
        values ('${company}', '${folder}', true) returning id
      )
      update public.documents set folder_id = folder.id from folder
      where company_id = '${company}'`);
  }

  /** Como si hubieran pasado esos días: todo lo que tiene fecha queda más cerca. */
  async letDaysPass(days: number) {
    const mine = `where company_id = '${await this.companyId()}'`;
    sql(`update public.document_dates set due_on = due_on - ${days} ${mine};
      update public.company_members
        set created_at = created_at - interval '${days} days' ${mine}`);
  }

  /** Chats viejos de esa persona: primero este, y después otros llamados "Chat 1", "Chat 2"… */
  async chats(name: string, others: number, { question, answer }: Record<"question" | "answer", string>) {
    const company = await this.companyId();
    const user = `(select id from auth.users where email = '${this.email(name)}')`;
    const save = (asked: string, answered: string) =>
      `select public.save_exchange('${company}', ${user}, null, '${asked}', '${answered}', '{}', '{}');`;
    const rest = Array.from({ length: others }, (_, index) => save(`Chat ${index + 1}`, "Sí"));
    sql([save(question, answer), ...rest].join("\n"));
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
    sql(`delete from public.companies where name like '${mine}'`);

    const { data } = await admin.auth.admin.listUsers({ perPage: 1000 });
    for (const { id, email } of data.users) {
      if (email?.includes(tag)) await admin.auth.admin.deleteUser(id);
    }
    await fetch(`${MAILBOX}/api/v1/search?query=${tag}`, { method: "DELETE" });
  }
}

/** Lo que hace la API al arrancar, sin apagar la que usan las demás pruebas. */
export function startUp() {
  const code = "from app.documents import fail_interrupted; fail_interrupted()";
  const env = { ...process.env, APP_ENV: "pruebas" };
  execFileSync(PYTHON, ["-c", code], { cwd: BACKEND, env });
}

function connect() {
  const { url, secretKey } = testKeys();
  return createClient(url, secretKey, {
    auth: { persistSession: false, autoRefreshToken: false, throwOnError: true },
  });
}
