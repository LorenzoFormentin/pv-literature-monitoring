/** Article details and screening result, available in the sample data for one record only. */
export const CASE_DETAILS: Record<string, CaseDetail> = {
  "AE-0026": {
    volumeIssue: "Vol. 12, No. 9",
    pages: "12–15",
    doi: "10.0000/jb.2026.09.012",
    citationUrl: "https://journalb.example/articles/2026-09-012",
    retrieved: "26 Nov 2026, 07:00 · by the crawler",
    abstract:
      "We report a 67-year-old woman treated with cardioxetan 20 mg daily for hypertension who developed jaundice after three months. Liver tests normalised six weeks after the drug was stopped.",
    passages: [
      {
        label: "Patient",
        text: "A 67-year-old woman on treatment for hypertension…",
      },
      {
        label: "Suspect active substance",
        text: "…had been taking cardioxetan 20 mg once daily for three months.",
      },
      {
        label: "Event",
        text: "Transaminases were markedly raised, consistent with drug-induced liver injury. She was admitted to hospital.",
      },
    ],
    reason:
      "The article describes an identifiable patient, a monitored active substance and an adverse event with a plausible time relationship.",
    criteria: "Model criteria v1.3",
  },
};

export type CaseDetail = {
  volumeIssue: string;
  pages: string;
  doi: string;
  citationUrl: string;
  retrieved: string;
  abstract: string;
  passages: { label: string; text: string }[];
  reason: string;
  criteria: string;
};

export const REPORT = {
  file: "AE-0026_report.docx · 48 KB",
  generated: "2 Dec 2026, 10:15",
  approvedBy: "Demo Operator",
  justification:
    "Data complete. Plausible time relationship between cardioxetan and the liver injury.",
  downloads: "1 · last 2 Dec 2026, 10:16",
};
