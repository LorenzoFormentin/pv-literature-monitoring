import { Navigate, Outlet, useLocation } from "react-router";
import type { Role } from "../lib/access";
import { useAuth } from "./context";

export function RequireSession() {
  const { session } = useAuth();
  const location = useLocation();
  if (session === undefined) return <p role="status">Loading…</p>;
  if (session === null)
    return (
      <Navigate to="/sign-in" replace state={{ from: location.pathname }} />
    );
  return <Outlet />;
}

/** Hiding a page is a convenience: the backend enforces the role on every request. */
export function RequireRole({ role }: { role: Role }) {
  const { session } = useAuth();
  return session?.role === role ? (
    <Outlet />
  ) : (
    <Navigate to="/settings/account" replace />
  );
}
