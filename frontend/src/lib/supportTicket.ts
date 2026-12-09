import type { paths } from "../api/schema";

export const supportPages = [
  "Dashboard",
  "Adverse events",
  "Duplicates",
  "Activity log",
  "Notifications",
  "Account",
  "Help",
  "Other",
] as const;

export type SupportDraft =
  paths["/support-tickets"]["post"]["requestBody"]["content"]["application/json"];
export type SupportPage = SupportDraft["page"];
export type SupportErrors = Partial<Record<keyof SupportDraft, string>>;

const control = /\p{Cc}|\p{Cs}|\p{Zl}|\p{Zp}/u;

export function validateSupport(draft: SupportDraft): SupportErrors {
  const errors: SupportErrors = {};
  if (
    !draft.subject.trim() ||
    Array.from(draft.subject.trim()).length > 120 ||
    control.test(draft.subject)
  ) {
    errors.subject = "Enter a single-line subject of 1–120 characters.";
  }
  if (
    !draft.description.trim() ||
    Array.from(draft.description.trim()).length > 2000 ||
    control.test(draft.description.replace(/[\t\r\n]/g, ""))
  ) {
    errors.description =
      "Enter a description of 1–2,000 characters using plain text.";
  }
  return errors;
}

export function sameSupportDraft(a: SupportDraft, b: SupportDraft): boolean {
  return (
    a.subject.trim() === b.subject.trim() &&
    a.page === b.page &&
    a.description.replace(/\r\n?/g, "\n").trim() ===
      b.description.replace(/\r\n?/g, "\n").trim()
  );
}
