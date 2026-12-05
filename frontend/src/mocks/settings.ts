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

export const CRITERIA = [["Languages", "Italian, English"]];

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
