import type { Tone } from "../components/ui/Badge";

export const ACCOUNT = [
  ["Name", "Demo Operator"],
  ["Email", "demo.operator@company.example"],
  ["Affiliate", "Local PV team"],
];

export const NOTIFICATION_PREFERENCES = [
  { label: "High priority records", channel: "In app and email", on: true },
  { label: "Possible duplicates", channel: "In app", on: true },
  { label: "Source check failures", channel: "Email", on: true },
  { label: "Weekly summary", channel: "Email, every Monday", on: false },
];

export const CRITERIA = [
  ["Monitored active substances", "cardioxetan, neurovaline, ostevadronate"],
  ["Languages", "Italian, English"],
  ["Crawler schedule", "Daily at 07:00 (CET)"],
];

export const VERSIONS: {
  name: string;
  note: string;
  state: string;
  tone: Tone;
}[] = [
  {
    name: "v1.4",
    note: "Draft · testing on the gold standard",
    state: "Testing",
    tone: "warning",
  },
  {
    name: "v1.3",
    note: "Approved 28 Nov by L. Neri",
    state: "Active",
    tone: "success",
  },
  { name: "v1.2", note: "Retired 28 Nov", state: "Retired", tone: "neutral" },
];

const s = (
  name: string,
  type: string,
  link: string,
  access: string,
  ok: boolean,
  day: string,
) => ({ name, type, link, access, ok, day });

export const SOURCES = [
  s(
    "Journal A",
    "Journal",
    "journala.example/archive",
    "Subscription",
    true,
    "30 Nov",
  ),
  s(
    "Journal B",
    "Journal",
    "journalb.example/issues",
    "Subscription",
    false,
    "30 Nov",
  ),
  s(
    "Congress C proceedings",
    "Congress proceedings",
    "congressc.example/abstracts",
    "Open access",
    true,
    "30 Nov",
  ),
  s(
    "Journal D",
    "Journal",
    "journald.example/current",
    "Subscription",
    true,
    "30 Nov",
  ),
  s(
    "Regional PV bulletin",
    "Bulletin",
    "bulletin.example/pv",
    "Open access",
    true,
    "29 Nov",
  ),
];
