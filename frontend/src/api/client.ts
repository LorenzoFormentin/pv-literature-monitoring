import { apiUrl } from "../lib/apiUrl";
import type { components } from "./schema";

export type LoginRequest = components["schemas"]["LoginRequest"];
export type SessionInfo = components["schemas"]["SessionInfo"];

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number) {
    super(`Request failed with status ${status}`);
    this.status = status;
  }
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  // Same origin: Vite forwards /api to the backend, so the session cookie just works.
  const response = await fetch(apiUrl("/api", path), init);
  if (!response.ok) throw new ApiError(response.status);
  return response;
}

export const api = {
  me: async (): Promise<SessionInfo> => (await request("/auth/me")).json(),
  login: async (body: LoginRequest): Promise<SessionInfo> => {
    const init = {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    };
    return (await request("/auth/login", init)).json();
  },
  logout: async (): Promise<void> =>
    void (await request("/auth/logout", { method: "POST" })),
};
