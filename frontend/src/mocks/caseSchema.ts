// TODO(info-mancante): the real case form fields come from `case_schema`; these mirror the Figma.
type Field = { label: string; value: string; wide?: boolean };

const f = (label: string, value: string, wide = false): Field => ({
  label,
  value,
  wide,
});

export const DRAFT_SECTIONS: { title: string; fields: Field[] }[] = [
  {
    title: "Article",
    fields: [
      f(
        "Title",
        "Hepatotoxicity during cardioxetan therapy: a case report",
        true,
      ),
      f("Authors", "M. Rossi, L. Bianchi"),
      f("Journal", "Journal B"),
      f("Year", "2026"),
      f("Volume", "12"),
      f("Pages", "12–15"),
      f("DOI", "10.0000/jb.2026.09.012"),
      f("Found date (day zero)", "26 Nov 2026"),
    ],
  },
  { title: "Patient", fields: [f("Age", "67 years"), f("Sex", "Female")] },
  {
    title: "Suspect active substance",
    fields: [
      f("Active substance", "cardioxetan"),
      f("Route", "Oral"),
      f("Dose", "20 mg"),
      f("Frequency", "Once daily"),
      f("Indication", "Hypertension"),
      f("Duration", "About 3 months"),
    ],
  },
  {
    title: "Adverse event",
    fields: [
      f("Reported term", "Liver injury"),
      f("MedDRA preferred term", "Drug-induced liver injury (to confirm)"),
      f("Onset", "September 2026"),
      f("Outcome", "Recovering"),
    ],
  },
  {
    title: "Seriousness",
    fields: [f("Seriousness", "Serious"), f("Criterion", "Hospitalisation")],
  },
  {
    title: "Primary source",
    fields: [f("Reporter", "M. Rossi (author)"), f("Country", "Italy")],
  },
];
