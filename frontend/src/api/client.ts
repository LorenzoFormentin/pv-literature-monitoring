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
export type ClinicalDraft = Schemas["ClinicalDraft"];
export type DraftEdit = Schemas["DraftEdit"];
export type DashboardInfo = Schemas["DashboardInfo"];
export type DuplicateRow = Schemas["PairRow"];
export type DuplicateDetail = Schemas["PairDetail"];
export type DuplicateEvidence = Schemas["Evidence"];
export type DuplicateDecision = Schemas["DecisionResult"];
export type NotificationItem = Schemas["NotificationItem"];
export type NotificationPage = Schemas["NotificationPage"];
export type NotificationFilter = "all" | "unread";
export type ActivityPage = Schemas["ActivityPage"];
export type ActivityRow = Schemas["ActivityRow"];
export type ActivityRun = Schemas["RunDetail"];
export type ExportCommand = Schemas["ExportCommand"];
export type ExportStatus = Schemas["ExportStatus"];

export class ApiError extends Error {
  readonly status: number;
  readonly detail?: string;
  readonly code?: string;
  readonly data?: unknown;
  constructor(status: number, detail?: string, code?: string, data?: unknown) {
    super(`Request failed with status ${status}`);
    this.status = status;
    this.detail = detail;
    this.code = code;
    this.data = data;
  }
}

/** A message to show for any failure of a request. */
export function describe(failure: unknown): string {
  return failure instanceof ApiError
    ? errorMessage(failure.status, failure.detail, failure.code)
    : errorMessage();
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  // Same origin: Vite forwards /api to the backend, so the session cookie just works.
  const response = await fetch(apiUrl("/api", path), init);
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const data = (body as { detail?: { code?: unknown } } | null)?.detail;
    const code = data?.code;
    throw new ApiError(
      response.status,
      errorDetail(body),
      typeof code === "string" ? code : undefined,
      data,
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

async function notificationRequest<T>(
  role: SessionInfo["role"],
  path: string,
  signal: AbortSignal,
  init?: RequestInit,
): Promise<T> {
  const headers = new Headers(init?.headers);
  headers.set("X-Notification-Role", role);
  return (await request(path, { ...init, headers, signal })).json();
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

  activity: async (
    query: string,
    signal: AbortSignal,
    run?: string,
  ): Promise<ActivityPage> =>
    (
      await request(
        run
          ? `/activity-log/runs/${run}/events?${query}`
          : `/activity-log?${query}`,
        { signal },
      )
    ).json(),
  activityRun: async (id: string, signal: AbortSignal): Promise<ActivityRun> =>
    (await request(`/activity-log/runs/${id}`, { signal })).json(),
  requestExport: async (
    body: ExportCommand,
    key: string,
    signal: AbortSignal,
  ): Promise<ExportStatus> =>
    (
      await request("/activity-exports", {
        ...withBody("POST", body),
        headers: { "Content-Type": "application/json", "Idempotency-Key": key },
        signal,
      })
    ).json(),
  activityExport: async (
    id: number,
    signal: AbortSignal,
  ): Promise<ExportStatus> =>
    (await request(`/activity-exports/${id}`, { signal })).json(),
  exportVersions: async (
    id: number,
    signal: AbortSignal,
    cursor?: string,
  ): Promise<Schemas["ExportVersionPage"]> =>
    (
      await request(
        `/activity-exports/${id}/versions${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`,
        { signal },
      )
    ).json(),
  downloadActivity: async (
    id: number,
    format: "word" | "json",
    version: number,
    signal: AbortSignal,
  ) => {
    const response = await request(
      `/activity-exports/${id}/artifacts/${format}/${version}/download`,
      { signal },
    );
    const bytes = await response.blob();
    if (signal.aborted) return;
    const blob = URL.createObjectURL(bytes);
    const anchor = document.createElement("a");
    anchor.href = blob;
    anchor.download =
      /filename="([^"]+)"/.exec(
        response.headers.get("Content-Disposition") ?? "",
      )?.[1] ?? `activity.${format === "word" ? "docx" : "json"}`;
    anchor.click();
    window.setTimeout(() => URL.revokeObjectURL(blob), 1000);
  },

  notifications: (
    role: SessionInfo["role"],
    status: NotificationFilter,
    cursor: string | null,
    signal: AbortSignal,
  ): Promise<NotificationPage> => {
    const query = new URLSearchParams({ status });
    if (cursor) query.set("cursor", cursor);
    return notificationRequest(role, `/notifications?${query}`, signal);
  },
  unreadNotifications: (
    role: SessionInfo["role"],
    signal: AbortSignal,
  ): Promise<Schemas["UnreadCount"]> =>
    notificationRequest(role, "/notifications/unread-count", signal),
  readNotification: (
    role: SessionInfo["role"],
    id: number,
    signal: AbortSignal,
  ): Promise<Schemas["ReadResult"]> =>
    notificationRequest(
      role,
      `/notifications/${id}/read`,
      signal,
      withBody("PUT", {}),
    ),
  readObservedNotifications: (
    role: SessionInfo["role"],
    observations: string[],
    signal: AbortSignal,
  ): Promise<Schemas["ReadResult"]> =>
    notificationRequest(
      role,
      "/notifications/read-all",
      signal,
      withBody("POST", { observations }),
    ),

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
  caseDraft: (id: string) => get<ClinicalDraft>(`/cases/${id}/draft`),
  saveCaseDraft: async (
    id: string,
    key: string,
    body: DraftEdit,
  ): Promise<ClinicalDraft> =>
    (
      await request(`/cases/${id}/draft`, {
        ...withBody("PATCH", body),
        headers: { "Content-Type": "application/json", "Idempotency-Key": key },
      })
    ).json(),
  rejectCase: async (id: number, key: string, body: Schemas["Rejection"]) =>
    (
      await request(`/cases/${id}/reject`, {
        ...withBody("POST", body),
        headers: { "Content-Type": "application/json", "Idempotency-Key": key },
      })
    ).json() as Promise<Schemas["ClinicalDecisionResult"]>,
  approveCase: async (
    id: string,
    key: string,
    body: Schemas["Approval"],
  ): Promise<Schemas["ClinicalDecisionResult"]> =>
    (
      await request(`/cases/${id}/approve`, {
        ...withBody("POST", body),
        headers: { "Content-Type": "application/json", "Idempotency-Key": key },
      })
    ).json(),
  approvedCase: (id: string) =>
    get<Schemas["ApprovedSheet"]>(`/cases/${id}/approved`),
  downloadCaseReport: async (id: string, report: number) => {
    const response = await request(`/cases/${id}/reports/${report}/download`);
    const blob = URL.createObjectURL(await response.blob());
    const anchor = document.createElement("a");
    anchor.href = blob;
    anchor.download =
      /filename="([^"]+)"/.exec(
        response.headers.get("Content-Disposition") ?? "",
      )?.[1] ?? "report.docx";
    anchor.click();
    window.setTimeout(() => URL.revokeObjectURL(blob), 1000);
  },
  caseStatusCounts: (query: string) =>
    get<StatusCounts>(`/cases/status-counts?${query}`),
};

export async function createSupportTicket(
  draft: import("../lib/supportTicket").SupportDraft,
  key: string,
  signal: AbortSignal,
  role: SessionInfo["role"],
): Promise<Schemas["SupportReceipt"]> {
  const init = withBody("POST", draft);
  const headers = new Headers(init.headers);
  headers.set("Idempotency-Key", key);
  headers.set("X-Support-Role", role);
  return (
    await request("/support-tickets", { ...init, headers, signal })
  ).json();
}
