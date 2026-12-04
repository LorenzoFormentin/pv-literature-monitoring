import type { Tone } from "../components/ui/Badge";

export type Activity = {
  time: string;
  at: string;
  user: string;
  action: string;
  detail: string;
  record: string;
  result: { label: string; tone: Tone } | null;
  isRun?: boolean;
};

const a = (
  at: string,
  time: string,
  user: string,
  action: string,
  detail: string,
  record: string,
  result: Activity["result"],
  isRun = false,
): Activity => ({ at, time, user, action, detail, record, result, isRun });

export const ACTIVITY: Activity[] = [
  a(
    "2026-12-02T10:15",
    "2 Dec 10:15",
    "Demo Operator",
    "Approved the report",
    "Word report AE-0026_report.docx created",
    "AE-0026",
    { label: "Approved", tone: "success" },
  ),
  a(
    "2026-12-02T09:58",
    "2 Dec 09:58",
    "Demo Operator",
    "Rejected the record",
    "Reason: not an adverse event, expected effect in a clinical trial population",
    "AE-0032",
    { label: "Excluded · rejected", tone: "neutral" },
  ),
  a(
    "2026-12-02T09:42",
    "2 Dec 09:42",
    "Demo Operator",
    "Saved the draft report",
    "Record moved to in progress",
    "AE-0027",
    { label: "In progress", tone: "info" },
  ),
  a(
    "2026-12-02T07:00",
    "2 Dec 07:00",
    "Scraper",
    "Crawler run · criteria v1.3",
    "3 sources · 17 articles read · 15 excluded by the criteria",
    "—",
    { label: "2 flagged", tone: "accent" },
    true,
  ),
  a(
    "2026-12-01T16:42",
    "1 Dec 16:42",
    "M. Verdi",
    "Marked not a duplicate",
    "Justification: different patient age",
    "AE-0030",
    { label: "Not a duplicate", tone: "neutral" },
  ),
  a(
    "2026-12-01T07:00",
    "1 Dec 07:00",
    "Scraper",
    "Crawler run · criteria v1.3",
    "3 sources · 9 articles read · 9 excluded by the criteria",
    "—",
    { label: "0 flagged", tone: "neutral" },
    true,
  ),
  a(
    "2026-11-30T11:05",
    "30 Nov 11:05",
    "L. Neri",
    "Approved model criteria v1.3",
    "Version 1.3 now active",
    "—",
    { label: "v1.3 active", tone: "neutral" },
  ),
  a(
    "2026-11-30T09:12",
    "30 Nov 09:12",
    "M. Verdi",
    "Downloaded the Word report",
    "AE-0022_report.docx",
    "AE-0022",
    null,
  ),
];
