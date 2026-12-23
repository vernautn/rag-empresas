import { supabase } from "./supabase";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Company = { id: string; name: string };

export type CompanyDocument = {
  id: string;
  filename: string;
  size_bytes: number;
  status: "pending" | "processing" | "ready" | "failed";
  error_message: string | null;
  created_at: string;
  can_delete: boolean;
};

export type Source = {
  document_id: string;
  filename: string;
  page_number: number | null;
  content: string;
};

export type People = {
  members: { user_id: string; email: string; role: "admin" | "member" }[];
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

export type Answer = { answer: string; sources: Source[]; file: GeneratedFile | null };

export type SavedConversation = { id: string; title: string };

export type SavedExchange = Answer & { id: number; question: string };

/** "pág. 3", o "diapositiva 3" en un PowerPoint. */
export const pageLabel = ({ filename, page_number }: Source) =>
  page_number === null
    ? undefined
    : `${/\.pptx$/i.test(filename) ? "diapositiva" : "pág."} ${page_number}`;

/** Su mensaje se le puede mostrar al usuario. */
export class ApiError extends Error {}

export function errorMessage(error: unknown): string {
  return error instanceof ApiError
    ? error.message
    : "Algo falló. Probá de nuevo en unos segundos.";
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
    const body = await response.json().catch(() => null);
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

const postJson = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const listCompanies = () => request<Company[]>("/companies");

export const createCompany = (name: string) =>
  request<Company>("/companies", postJson({ name }));

export const listDocuments = (companyId: string) =>
  request<CompanyDocument[]>(`/companies/${companyId}/documents?limit=100`);

export function uploadDocument(companyId: string, file: File) {
  const body = new FormData();
  body.append("file", file);
  return request<CompanyDocument>(`/companies/${companyId}/documents`, {
    method: "POST",
    body,
  });
}

export const askQuestion = (companyId: string, question: string, conversationId?: string) =>
  request<SavedExchange & { conversation_id: string }>(
    `/companies/${companyId}/questions`,
    postJson({ question, conversation_id: conversationId }),
  );

const remove = (path: string) => request<null>(path, { method: "DELETE" });

export const deleteDocument = (companyId: string, id: string) =>
  remove(`/companies/${companyId}/documents/${id}`);

export const listConversations = (companyId: string) =>
  request<SavedConversation[]>(`/companies/${companyId}/conversations`);

export const getExchanges = (companyId: string, id: string) =>
  request<SavedExchange[]>(`/companies/${companyId}/conversations/${id}`);

export const getFilePreview = ({ path }: GeneratedFile) =>
  request<FilePreview>(`${path}/preview`);

export async function downloadFile({ name, path }: GeneratedFile, format: FileFormat) {
  const url = URL.createObjectURL(await (await send(`${path}?format=${format}`)).blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = name.replace(/\w+$/, format);
  link.click();
  // El navegador necesita la dirección hasta que empieza la descarga.
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export const deleteConversation = (companyId: string, id: string) =>
  remove(`/companies/${companyId}/conversations/${id}`);

export const listPeople = (companyId: string) =>
  request<People>(`/companies/${companyId}/people`);

export const invitePerson = (companyId: string, email: string) =>
  request<Invitation>(`/companies/${companyId}/invitations`, postJson({ email }));

export const cancelInvitation = (companyId: string, id: string) =>
  remove(`/companies/${companyId}/invitations/${id}`);

export const removeMember = (companyId: string, userId: string) =>
  remove(`/companies/${companyId}/members/${userId}`);

export const listInvitations = () => request<ReceivedInvitation[]>("/invitations");

export const acceptInvitation = (id: string) =>
  request<Company>(`/invitations/${id}/accept`, { method: "POST" });

export const declineInvitation = (id: string) => remove(`/invitations/${id}`);
