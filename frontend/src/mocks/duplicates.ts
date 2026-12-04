export type Duplicate = {
  id: string;
  match: string;
  matchNote: string;
  similarity: "High" | "Medium" | "Low";
};

export const DUPLICATES: Duplicate[] = [
  {
    id: "AE-0029",
    match: "AE-0014",
    matchNote: "Approved · Congress C",
    similarity: "High",
  },
  {
    id: "AE-0033",
    match: "AE-0030",
    matchNote: "To be reviewed · Journal D",
    similarity: "Medium",
  },
];

export type Comparison = {
  fields: {
    field: string;
    left: string;
    right: string;
    weight: string;
    match: "Same" | "Similar" | "Different";
  }[];
  explanation: string;
  method: string;
};

const c = (
  field: string,
  left: string,
  right: string,
  weight: string,
  match: "Same" | "Similar" | "Different",
) => ({ field, left, right, weight, match });

export const COMPARISONS: Record<string, Comparison> = {
  "AE-0029": {
    fields: [
      c("Patient", "Woman, 67 years", "Woman, 67 years", "High", "Same"),
      c(
        "Suspect active substance",
        "cardioxetan 20 mg/day",
        "cardioxetan 20 mg/day",
        "High",
        "Same",
      ),
      c("Event", "Liver injury", "Cholestatic hepatitis", "High", "Similar"),
      c("Event onset", "September 2026", "September 2026", "Medium", "Same"),
      c("Authors", "M. Rossi, L. Bianchi", "M. Rossi", "Medium", "Similar"),
      c(
        "Journal",
        "Journal B, Vol. 12 No. 9",
        "Congress C proceedings 2026",
        "Low",
        "Different",
      ),
      c(
        "DOI",
        "10.0000/jb.2026.09.012",
        "10.0000/cc.2026.044",
        "Low",
        "Different",
      ),
    ],
    explanation:
      "Patient, drug and first author match. The event uses a different but compatible term. The same case was probably presented at a congress and then published in a journal.",
    method: "Rules + semantic similarity + model explanation · criteria v1.3",
  },
};
