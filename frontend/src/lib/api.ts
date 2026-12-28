import { supabase } from "./supabase";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Company = {
  id: string;
  name: string;
  is_admin: boolean;
  /** Es la demo: se puede mirar y preguntar, pero no cambiar nada. */
  only_look: boolean;
};

export type CompanyDocument = {
  id: string;
  filename: string;
  size_bytes: number;
  status: "pending" | "processing" | "ready" | "failed";
  error_message: string | null;
  created_at: string;
  /** null: sin carpeta, lo ve toda la empresa. */
  folder_id: string | null;
  /** También dice si lo puede mover o reemplazar. */
  can_delete: boolean;
  /** Las versiones que reemplazó. */
  previous_ids: string[];
  /** Si ya se buscaron sus vencimientos. "none": se subió antes de que se buscaran. */
  dates_status: "none" | "searching" | "ready" | "failed";
  /** Puede tener más de los que se encontraron. */
  more_dates: boolean;
  /** La versión nueva, mientras se lee o si no se pudo. Hasta que esté lista, sigue valiendo esta. */
  replacement: {
    filename: string;
    status: "pending" | "processing" | "failed";
    error_message: string | null;
  } | null;
};

/** Uno que ya estaba subido y es igual, o solo se llama igual. */
export type Duplicate = {
  document_id: string;
  filename: string;
  folder_name: string | null;
  same_content: boolean;
  can_replace: boolean;
};

export type FolderData = { name: string; restricted: boolean; user_ids: string[] };

/** `user_ids` dice quiénes la ven además de los administradores, y solo a ellos. */
export type Folder = FolderData & { id: string };

export type Usage = {
  plan: string;
  renews_on: string;
  limits: {
    kind: "questions" | "files" | "documents" | "readings";
    used: number;
    quota: number;
  }[];
};

export type ActivityAction =
  | "company_created"
  | "member_joined"
  | "member_left"
  | "member_removed"
  | "admin_granted"
  | "admin_revoked"
  | "document_uploaded"
  | "document_replaced"
  | "document_moved"
  | "document_deleted";

/** Los correos y los nombres, tal como eran en ese momento. */
export type ActivityEntry = {
  id: number;
  happened_at: string;
  action: ActivityAction;
  actor_email: string;
  document_name: string | null;
  /** Solo si reemplazó a otro: el nombre que tenía ese. */
  previous_name: string | null;
  /** null: sin carpeta. */
  from_folder: string | null;
  to_folder: string | null;
  person_email: string | null;
};

export type ActivitySummary = {
  /** Desde cuándo hay registro. */
  since: string;
  /** Todas las que aparecen, aunque ya no estén en la empresa. */
  people: { user_id: string; email: string }[];
};

export type Source = {
  document_id: string;
  filename: string;
  page_number: number | null;
  content: string;
};

/** Algo que vence, según un documento. */
export type DocumentDate = {
  id: number;
  document_id: string;
  filename: string;
  due_on: string;
  title: string;
  /** La frase del documento que lo dice. */
  quote: string;
  /** La que dice desde cuándo se cuenta, si estaba en otro lado. */
  start_quote: string | null;
  calculated: boolean;
  page_number: number | null;
  /** "review": estaba confirmada, y la versión nueva del documento ya no dice lo mismo. */
  status: "proposed" | "confirmed" | "review";
  /** null: los de la empresa. */
  notice_days: number | null;
  can_edit: boolean;
  /** Avisa hoy, y esa persona todavía no lo marcó como visto. */
  alert: boolean;
};

export type CompanyDates = { today: string; notice_days: number; dates: DocumentDate[] };

/** Lo que no va, queda como estaba. */
export type DateReview = {
  status: "confirmed" | "dismissed";
  due_on?: string;
  title?: string;
  notice_days?: number | null;
};

export type Role = "admin" | "member";

export type People = {
  members: { user_id: string; email: string; role: Role }[];
  invitations: Invitation[];
};

export type Invitation = { id: string; email: string };

export type ReceivedInvitation = { id: string; company_name: string };

export type FileFormat = "docx" | "xlsx" | "pdf";

/** Archivo que armó la IA. `path` es la ruta de la API para descargarlo. */
export type GeneratedFile = {
  name: string;
  path: string;
  /** El primero es el que se pidió. */
  formats: FileFormat[];
};

/** Lo que llevan los Word y los PDF de la empresa. Lo vacío sale como siempre. */
export type BrandData = {
  legal_name: string;
  tax_number: string;
  address: string;
  phone: string;
  email: string;
  website: string;
  footer: string;
  /** "#rrggbb" */
  color: string;
  font: "" | "arial" | "times" | "verdana";
};

/** Con `file`, es uno nuevo sin guardar. Sin `url`, está guardado pero no se pudo traer. */
export type BrandLogo = { url?: string; file?: File };

export type SheetPreview = {
  name: string;
  headers: string[];
  numeric: boolean[];
  rows: string[][];
  total: string[] | null;
};

export type WordPreview = {
  format: "docx";
  title: string;
  blocks: {
    type: "heading" | "paragraph" | "bullet" | "table";
    text: string;
    table: string[][];
    /** Números de `sources`, contando desde 1. */
    references: number[];
  }[];
  sources: string[];
};

export type FilePreview = { format: "xlsx"; sheets: SheetPreview[] } | WordPreview;

export type Answer = {
  answer: string;
  sources: Source[];
  file: GeneratedFile | null;
  /** Usó documentos que esa persona ya no puede ver: lo demás viene vacío. */
  hidden: boolean;
  /** Los documentos que usó y después se reemplazaron por otra versión. */
  outdated: string[];
};

export type SavedConversation = {
  id: string;
  title: string;
  /** Los elegidos para ese chat. null: todos. */
  document_ids: string[] | null;
};

export type FoundConversation = SavedConversation & {
  /** El pedazo donde está lo que se buscó. null: está en el nombre. */
  excerpt: string | null;
};

export type SavedExchange = Answer & { id: number; question: string };

/** Cuando se pide resumir o comparar sin decir qué: los documentos que pueden ser. */
export type Offer = {
  task: "summary" | "comparison";
  documents: { document_id: string; filename: string }[];
};

export type NewExchange = SavedExchange & { conversation_id: string; offer: Offer | null };

/** Un documento para leer entero, o solo esas páginas. */
export type ReadingChoice = { document_id: string; first_page?: number; last_page?: number };

export type LongReading = {
  /** Cuántas páginas entran, entre todos. */
  readable: number;
  /** Sin `pages`, no se puede elegir una parte. */
  documents: { document_id: string; filename: string; pages: number | null }[];
};

/** "pág. 3", o "diapositiva 3" en un PowerPoint. */
export const pageLabel = ({ filename, page_number }: Pick<Source, "filename" | "page_number">) =>
  page_number === null
    ? undefined
    : `${/\.pptx$/i.test(filename) ? "diapositiva" : "pág."} ${page_number}`;

/** Su mensaje se le puede mostrar al usuario. */
export class ApiError extends Error {}

/** No se subió nada: falta que la persona elija qué hacer. */
export class DuplicateError extends ApiError {
  constructor(
    message: string,
    readonly duplicate: Duplicate,
  ) {
    super(message);
  }
}

/** No se leyó nada ni se descontó: falta elegir qué páginas. */
export class TooLongError extends ApiError {
  constructor(
    message: string,
    readonly reading: LongReading,
  ) {
    super(message);
  }
}

/** Avisa que puede haber cambiado lo que esta persona tiene permitido, con la app abierta. */
export const access = new EventTarget();
export const checkAccess = () => access.dispatchEvent(new Event("check"));

export function errorMessage(error: unknown): string {
  return error instanceof ApiError
    ? error.message
    : "Algo falló. Probá de nuevo en unos segundos.";
}

const WAKE_UP_MS = 180_000;

/** Donde está publicada, la API se apaga si nadie la usa y puede tardar un par de minutos en prender. */
export async function waitForServer(): Promise<void> {
  const giveUp = Date.now() + WAKE_UP_MS;
  while (Date.now() < giveUp) {
    const awake = await fetch(`${API_URL}/health`)
      .then(async (response) => {
        await response.text(); // Sin leerla, el pedido queda abierto.
        return response.ok;
      })
      .catch(() => false);
    if (awake) return;
    await new Promise((resolve) => setTimeout(resolve, 2000));
  }
  // Sigue sin prender: el error lo muestra el pedido que venga después.
}

async function send(path: string, init: RequestInit = {}): Promise<Response> {
  const { data } = await supabase.auth.getSession();
  const headers = new Headers(init.headers);
  if (data.session) headers.set("Authorization", `Bearer ${data.session.access_token}`);

  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, { ...init, headers });
  } catch {
    throw new ApiError("No hay conexión con el servidor. Revisá que esté encendido.");
  }
  if (!response.ok) {
    if (response.status === 403 || response.status === 404) checkAccess();
    const body = await response.json().catch(() => null);
    if (body?.duplicate) throw new DuplicateError(body.detail, body.duplicate);
    if (body?.too_long) throw new TooLongError(body.detail, body.too_long);
    // FastAPI manda `detail` como lista en los errores de validación.
    throw new ApiError(
      typeof body?.detail === "string"
        ? body.detail
        : "El servidor no pudo completar el pedido. Probá de nuevo.",
    );
  }
  return response;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await send(path, init);
  return (response.status === 204 ? null : await response.json()) as T;
}

const sendJson = (method: "POST" | "PUT" | "PATCH", body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const listCompanies = () => request<Company[]>("/companies");

export const createCompany = (name: string) =>
  request<Company>("/companies", sendJson("POST", { name }));

export const listDocuments = (companyId: string) =>
  request<CompanyDocument[]>(`/companies/${companyId}/documents?limit=1000`);

export type UploadOptions = {
  folderId?: string;
  /** El documento al que reemplaza. Va a la carpeta donde esté ese. */
  replaces?: string;
  /** Lo sube aunque haya otro con el mismo nombre. */
  keepBoth?: boolean;
};

export function uploadDocument(
  companyId: string,
  file: File,
  { folderId, replaces, keepBoth }: UploadOptions,
) {
  const body = new FormData();
  if (folderId) body.append("folder_id", folderId);
  if (replaces) body.append("replaces", replaces);
  if (keepBoth) body.append("keep_both", "true");
  body.append("file", file);
  return request<CompanyDocument>(`/companies/${companyId}/documents`, {
    method: "POST",
    body,
  });
}

export const moveDocument = (companyId: string, id: string, folderId: string | null) =>
  request<CompanyDocument>(
    `/companies/${companyId}/documents/${id}`,
    sendJson("PATCH", { folder_id: folderId }),
  );

/** Sigue aparte: el documento dice cómo va en `dates_status`. */
export const searchDates = (companyId: string, documentId: string) =>
  request<null>(`/companies/${companyId}/documents/${documentId}/dates`, { method: "POST" });

export const listDates = (companyId: string) =>
  request<CompanyDates>(`/companies/${companyId}/dates`);

export const reviewDate = (companyId: string, id: number, review: DateReview) =>
  request<void>(`/companies/${companyId}/dates/${id}`, sendJson("PATCH", review));

export const seeDates = (companyId: string, ids: number[]) =>
  request<void>(`/companies/${companyId}/dates/seen`, sendJson("POST", { date_ids: ids }));

export const setNoticeDays = (companyId: string, days: number) =>
  request<void>(`/companies/${companyId}/notice-days`, sendJson("PUT", { days }));

export const listFolders = (companyId: string) =>
  request<Folder[]>(`/companies/${companyId}/folders`);

export const saveFolder = (companyId: string, data: FolderData, id?: string) =>
  request<Folder>(
    `/companies/${companyId}/folders${id ? `/${id}` : ""}`,
    sendJson(id ? "PUT" : "POST", data),
  );

export const getUsage = (companyId: string) => request<Usage>(`/companies/${companyId}/usage`);

export const getActivitySummary = (companyId: string) =>
  request<ActivitySummary>(`/companies/${companyId}/activity/summary`);

/** Del más nuevo al más viejo. Los filtros vacíos no filtran. */
export function listActivity(
  companyId: string,
  { person, action, before }: { person: string; action: string; before?: number },
) {
  const query = new URLSearchParams();
  if (person) query.set("person_id", person);
  if (action) query.set("action", action);
  if (before) query.set("before", String(before));
  return request<{ entries: ActivityEntry[]; next: number | null }>(
    `/companies/${companyId}/activity?${query}`,
  );
}

type AnswerEvent = { text: string } | { exchange: NewExchange } | { error: string };

const CUT =
  "Se cortó la conexión. Si la respuesta llegó a terminarse, la vas a ver al recargar la página.";

/** Recibe cada pedazo de la respuesta a medida que la IA lo escribe. */
export type OnText = (text: string) => void;

/** Sin `documentIds`, responde con todos los documentos. */
export const askQuestion = (
  companyId: string,
  question: string,
  onText: OnText,
  conversationId?: string,
  documentIds?: string[],
) =>
  streamAnswer(`/companies/${companyId}/questions/stream`, onText, {
    question,
    conversation_id: conversationId,
    document_ids: documentIds?.length ? documentIds : null,
  });

/** Con un documento lo resume, y con dos los compara. */
export const readDocuments = (
  companyId: string,
  documents: ReadingChoice[],
  onText: OnText,
  conversationId?: string,
) =>
  streamAnswer(`/companies/${companyId}/readings/stream`, onText, {
    documents,
    conversation_id: conversationId,
  });

/** Cuántos documentos enteros puede leer todavía la empresa este mes. */
export const getReadingsLeft = (companyId: string) =>
  request<{ left: number; quota: number }>(`/companies/${companyId}/readings`);

async function streamAnswer(path: string, onText: OnText, body: unknown): Promise<NewExchange> {
  const response = await send(path, sendJson("POST", body));
  for await (const line of readLines(response)) {
    const event = JSON.parse(line) as AnswerEvent;
    if ("exchange" in event) return event.exchange;
    if ("error" in event) throw new ApiError(event.error);
    onText(event.text);
  }
  throw new ApiError(CUT);
}

/** Solo renglones completos: uno cortado a la mitad no se puede leer. */
async function* readLines(response: Response) {
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  while (true) {
    const { done, value } = await reader.read().catch(() => {
      throw new ApiError(CUT);
    });
    if (done) return;
    const lines = (rest + value).split("\n");
    rest = lines.pop()!;
    yield* lines;
  }
}

const remove = (path: string) => request<null>(path, { method: "DELETE" });

export const deleteDocument = (companyId: string, id: string) =>
  remove(`/companies/${companyId}/documents/${id}`);

/** Descarta la versión nueva que no se pudo leer. */
export const discardReplacement = (companyId: string, id: string) =>
  remove(`/companies/${companyId}/documents/${id}/replacement`);

export const deleteFolder = (companyId: string, id: string) =>
  remove(`/companies/${companyId}/folders/${id}`);

export const listConversations = (companyId: string) =>
  request<SavedConversation[]>(`/companies/${companyId}/conversations`);

/** En los nombres, las preguntas y las respuestas de todos los chats de esta persona. */
export const searchConversations = (companyId: string, text: string) =>
  request<FoundConversation[]>(
    `/companies/${companyId}/conversations/search`,
    sendJson("POST", { text }),
  );

export const renameConversation = (companyId: string, id: string, title: string) =>
  request<null>(`/companies/${companyId}/conversations/${id}`, sendJson("PATCH", { title }));

export const getExchanges = (companyId: string, id: string) =>
  request<SavedExchange[]>(`/companies/${companyId}/conversations/${id}`);

export const getFilePreview = ({ path }: GeneratedFile) =>
  request<FilePreview>(`${path}/preview`);

export async function downloadFile({ name, path }: GeneratedFile, format: FileFormat) {
  const response = await send(`${path}?format=${format}`);
  saveAs(await response.blob(), name.replace(/\w+$/, format));
}

export function saveAs(content: Blob, name: string) {
  const url = URL.createObjectURL(content);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  // El navegador necesita la dirección hasta que empieza la descarga.
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export const getBrand = (companyId: string) =>
  request<BrandData & { has_logo: boolean }>(`/companies/${companyId}/brand`);

export async function getLogo(companyId: string): Promise<BrandLogo> {
  const response = await send(`/companies/${companyId}/brand/logo`);
  return { url: URL.createObjectURL(await response.blob()) };
}

/** Sin `logo`, se quita el que haya. */
export const saveBrand = (companyId: string, data: BrandData, logo?: BrandLogo) =>
  request<null>(`/companies/${companyId}/brand`, { method: "PUT", body: brandForm(data, logo) });

/** Un archivo de ejemplo con lo que hay en la pantalla, sin guardarlo. */
export async function downloadSample(
  companyId: string,
  data: BrandData,
  logo: BrandLogo | undefined,
  format: "docx" | "pdf",
) {
  const path = `/companies/${companyId}/brand/sample?format=${format}`;
  const response = await send(path, { method: "POST", body: brandForm(data, logo) });
  saveAs(await response.blob(), `Ejemplo.${format}`);
}

function brandForm(data: BrandData, logo?: BrandLogo) {
  const body = new FormData();
  for (const [name, value] of Object.entries(data)) body.append(name, value);
  if (logo?.file) body.append("logo", logo.file);
  if (!logo) body.append("remove_logo", "true");
  return body;
}

export const deleteConversation = (companyId: string, id: string) =>
  remove(`/companies/${companyId}/conversations/${id}`);

export const listPeople = (companyId: string) =>
  request<People>(`/companies/${companyId}/people`);

export const invitePerson = (companyId: string, email: string) =>
  request<Invitation>(`/companies/${companyId}/invitations`, sendJson("POST", { email }));

export const cancelInvitation = (companyId: string, id: string) =>
  remove(`/companies/${companyId}/invitations/${id}`);

export const changeRole = (companyId: string, userId: string, role: Role) =>
  request<null>(`/companies/${companyId}/members/${userId}`, sendJson("PATCH", { role }));

export const removeMember = (companyId: string, userId: string) =>
  remove(`/companies/${companyId}/members/${userId}`);

export const listInvitations = () => request<ReceivedInvitation[]>("/invitations");

export const acceptInvitation = (id: string) =>
  request<Company>(`/invitations/${id}/accept`, { method: "POST" });

export const declineInvitation = (id: string) => remove(`/invitations/${id}`);
