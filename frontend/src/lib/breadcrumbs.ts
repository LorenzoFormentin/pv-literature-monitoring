import { caseNumber, isRealCaseId } from "./caseList";

const SECTIONS: Record<string, string> = {
  "": "Dashboard",
  "adverse-events": "Adverse events",
  duplicates: "Duplicates",
  "activity-log": "Activity log",
  settings: "Settings",
  help: "Help",
};

// Pages that read everything from the API, or flag their own sample parts.
// The Adverse events list reads the API since T17; the pages of a real case (a number in the address)
// read it or show only a notice, never sample data (ADR 0016, 0017).
// The dashboard reads the API since T19 ("/" is "" once the trailing slash is cut; ADR 0018).
const REAL_PAGES = [
  "",
  "/settings/sources",
  "/settings/criteria",
  "/adverse-events",
  "/help",
];

/** Whether the whole page must be flagged as sample data (ADR 0009). */
export function showsSampleData(pathname: string): boolean {
  const path = pathname.replace(/\/$/, "");
  const [section, id] = path.split("/").filter(Boolean);
  if (section === "duplicates" || section === "activity-log") return false;
  const ofRealCase = section === "adverse-events" && isRealCaseId(id);
  return !REAL_PAGES.includes(path) && !ofRealCase;
}

/** The page name shown after "Home". */
export function pageName(pathname: string): string {
  const [section = "", id, step] = pathname.split("/").filter(Boolean);
  if (!id || section === "settings")
    return SECTIONS[section] ?? "Page not found";
  if (section === "duplicates") return "Duplicates";
  if (section === "activity-log" && id === "runs" && step)
    return `Search ${step}`;
  const name = isRealCaseId(id) ? caseNumber(Number(id)) : id;
  return step === "approve" ? `${name} · Approve` : name;
}
