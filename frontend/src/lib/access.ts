export type Role = "user" | "superadmin";

export const ROLE_LABELS: Record<Role, string> = {
  user: "User",
  superadmin: "Super admin",
};

export const SETTINGS_TABS: { path: string; label: string; roles: Role[] }[] = [
  {
    path: "/settings/account",
    label: "Account",
    roles: ["user", "superadmin"],
  },
  {
    path: "/settings/criteria",
    label: "Model criteria",
    roles: ["superadmin"],
  },
  { path: "/settings/sources", label: "Sources", roles: ["superadmin"] },
];

export function settingsTabs(role: Role) {
  return SETTINGS_TABS.filter((tab) => tab.roles.includes(role));
}

/** Where to go after sign-in: only paths inside this app, never another site. */
export function returnPath(from: unknown): string {
  return typeof from === "string" &&
    /^\/(?![/\\])/.test(from) &&
    from !== "/sign-in"
    ? from
    : "/";
}
