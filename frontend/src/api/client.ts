import { errorDetail, errorMessage } from "../lib/apiError";
import { apiUrl } from "../lib/apiUrl";
import type { components } from "./schema";

type Schemas = components["schemas"];
export type LoginRequest = Schemas["LoginRequest"];
export type SessionInfo = Schemas["SessionInfo"];
export type SourceInfo = Schemas["SourceInfo"];
export type SourceInput = Schemas["SourceInput"];
export type ProductInfo = Schemas["ProductInfo"];
export type ProductInput = Schemas["ProductInput"];
export type SearchSettings = Schemas["SearchSettings"];
export type RunInfo = Schemas["RunInfo"];
export type JournalPage = Schemas["JournalPage"];
export type ArticlePage = Schemas["ArticlePage"];
export type EventPage = Schemas["EventPage"];
export type StatusCounts = Schemas["StatusCounts"];
export type CaseDetail = Schemas["CaseDetail"];
export type DashboardInfo = Schemas["DashboardInfo"];
export type DuplicateRow = Schemas["PairRow"];
export type DuplicateDetail = Schemas["PairDetail"];
export type DuplicateEvidence = Schemas["Evidence"];
export type DuplicateDecision = Schemas["DecisionResult"];

export class ApiError extends Error {
  readonly status: number;
  readonly detail?: string;
  readonly code?: string;
  constructor(status: number, detail?: string, code?: string) {
    super(`Request failed with status ${status}`);
    this.status = status;
    this.detail = detail;
    this.code = code;
  }
}

/** A message to show for any failure of a request. */
export function describe(failure: unknown): string {
  return failure instanceof ApiError
    ? errorMessage(failure.status, failure.detail)
    : errorMessage();
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  // Same origin: Vite forwards /api to the backend, so the session cookie just works.
  const response = await fetch(apiUrl("/api", path), init);
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const code = (body as { detail?: { code?: unknown } } | null)?.detail?.code;
    throw new ApiError(
      response.status,
      errorDetail(body),
      typeof code === "string" ? code : undefined,
    );
  }
  return response;
}

function withBody(method: string, body?: unknown): RequestInit {
  if (body === undefined) return { method };
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

async function get<T>(path: string): Promise<T> {
  return (await request(path)).json();
}

async function send<T>(
  method: string,
  path: string,
  body?: unknown,
): Promise<T> {
  return (await request(path, withBody(method, body))).json();
}

/** Create when there is no id, replace otherwise. */
function save<T>(path: string, body: unknown, id?: number): Promise<T> {
  return id === undefined
    ? send("POST", path, body)
    : send("PUT", `${path}/${id}`, body);
}

export const api = {
  me: () => get<SessionInfo>("/auth/me"),
  login: (body: LoginRequest) => send<SessionInfo>("POST", "/auth/login", body),
  logout: async (): Promise<void> =>
    void (await request("/auth/logout", { method: "POST" })),

  sources: () => get<SourceInfo[]>("/sources"),
  adapters: () => get<string[]>("/sources/adapters"),
  saveSource: (body: SourceInput, id?: number) =>
    save<SourceInfo>("/sources", body, id),

  products: () => get<ProductInfo[]>("/products"),
  saveProduct: (body: ProductInput, id?: number) =>
    save<ProductInfo>("/products", body, id),
  deleteProduct: async (id: number): Promise<void> =>
    void (await request(`/products/${id}`, { method: "DELETE" })),

  searchSettings: () => get<SearchSettings>("/settings/search"),
  saveSearchSettings: (body: SearchSettings) =>
    send<SearchSettings>("PUT", "/settings/search", body),
  startSearch: () => send<RunInfo>("POST", "/search-runs"),

  // The query strings are built by lib/caseList.ts from allowed values only.
  caseJournals: (query: string) =>
    get<JournalPage>(`/cases/by-journal?${query}`),
  caseArticles: (query: string) =>
    get<ArticlePage>(`/cases/by-article?${query}`),
  caseEvents: (query: string) => get<EventPage>(`/cases?${query}`),
  dashboard: () => get<DashboardInfo>("/dashboard"),
  duplicates: (query: string) =>
    get<Schemas["PairPage"]>(`/duplicates?${query}`),
  duplicateCounts: () => get<Schemas["DuplicateCounts"]>("/duplicates/counts"),
  duplicateDetail: (level: DuplicateRow["level"], id: number) =>
    get<DuplicateDetail>(`/duplicates/${level}/${id}`),
  duplicateHistory: (level: DuplicateRow["level"], id: number) =>
    get<Schemas["DecisionPage"]>(`/duplicates/${level}/${id}/decisions`),
  decideDuplicate: async (
    level: DuplicateRow["level"],
    id: number,
    key: string,
    body: Schemas["DecisionRequest"],
  ): Promise<DuplicateDecision> =>
    (
      await request(`/duplicates/${level}/${id}/decisions`, {
        ...withBody("POST", body),
        headers: { "Content-Type": "application/json", "Idempotency-Key": key },
      })
    ).json(),
  caseDetail: (id: number) => get<CaseDetail>(`/cases/${id}`),
  caseStatusCounts: (query: string) =>
    get<StatusCounts>(`/cases/status-counts?${query}`),
};
