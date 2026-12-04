import { useEffect, useState, type ReactNode } from "react";
import { api, type SessionInfo } from "../api/client";
import { AuthContext, type Auth } from "./context";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<SessionInfo | null>();

  useEffect(() => {
    api.me().then(setSession, () => setSession(null));
  }, []);

  const auth: Auth = {
    session,
    signIn: async (body) => setSession(await api.login(body)),
    signOut: async () => {
      await api.logout();
      setSession(null);
    },
  };
  return <AuthContext value={auth}>{children}</AuthContext>;
}
