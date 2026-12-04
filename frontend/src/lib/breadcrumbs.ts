const SECTIONS: Record<string, string> = {
  "": "Dashboard",
  "adverse-events": "Adverse events",
  duplicates: "Duplicates",
  "activity-log": "Activity log",
  settings: "Settings",
  help: "Help",
};

/** The page name shown after "Home". */
export function pageName(pathname: string): string {
  const [section = "", id, step] = pathname.split("/").filter(Boolean);
  if (!id || section === "settings")
    return SECTIONS[section] ?? "Page not found";
  return step === "approve" ? `${id} · Approve` : id;
}
