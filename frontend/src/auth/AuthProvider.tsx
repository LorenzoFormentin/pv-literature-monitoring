import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { api, type SessionInfo } from "../api/client";
import { AuthContext, type Auth } from "./context";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<SessionInfo | null>();
  const generation = useRef(0);

  const refreshSession = useCallback(async () => {
    const request = ++generation.current;
    const current = await api.me().catch(() => null);
    if (request === generation.current) setSession(current);
  }, []);
  useEffect(() => {
    void refreshSession();
  }, [refreshSession]);

  const auth: Auth = {
    session,
    refreshSession,
    signIn: async (body) => {
      const current = await api.login(body);
      generation.current++;
      setSession(current);
    },
    signOut: async () => {
      await api.logout();
      generation.current++;
      setSession(null);
    },
  };
  return <AuthContext value={auth}>{children}</AuthContext>;
}
