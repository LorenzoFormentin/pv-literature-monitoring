const SECTIONS: Record<string, string> = {
  "": "Dashboard",
  "adverse-events": "Adverse events",
  duplicates: "Duplicates",
  "activity-log": "Activity log",
  settings: "Settings",
  help: "Help",
};

// Pages that read everything from the API, or flag their own sample parts.
const REAL_PAGES = ["/settings/sources", "/settings/criteria"];

/** Whether the whole page must be flagged as sample data (ADR 0009). */
export function showsSampleData(pathname: string): boolean {
  return !REAL_PAGES.includes(pathname.replace(/\/$/, ""));
}

/** The page name shown after "Home". */
export function pageName(pathname: string): string {
  const [section = "", id, step] = pathname.split("/").filter(Boolean);
  if (!id || section === "settings")
    return SECTIONS[section] ?? "Page not found";
  return step === "approve" ? `${id} · Approve` : id;
}
