import { createContext, useContext } from "react";
import type { LoginRequest, SessionInfo } from "../api/client";

export type Auth = {
  /** undefined while the current session is being checked. */
  session: SessionInfo | null | undefined;
  signIn: (body: LoginRequest) => Promise<void>;
  signOut: () => Promise<void>;
  refreshSession: () => Promise<void>;
};

export const AuthContext = createContext<Auth | null>(null);

export function useAuth(): Auth {
  const auth = useContext(AuthContext);
  if (!auth) throw new Error("useAuth needs an AuthProvider");
  return auth;
}
