type Guide = {
  id: string;
  title: string;
  summary: string;
  steps: readonly string[];
};

export const guides: readonly Guide[] = [
  {
    id: "adverse-case",
    title: "Reviewing a possible adverse case",
    summary: "Article details, passages and record status",
    steps: [
      "Open Adverse events and choose the journal, article or event view. Use search and the available filters to locate the record, then open its case detail.",
      "Read the article citation and source link, the available case fields and the cited passages. Compare the field values with the passage references. Missing values are shown as not reported.",
      "To be reviewed indicates an open case. In progress indicates review has begun. Approved records a clinical decision, and the Word file may still be generating. The system retains excluded cases internally. They are hidden from operational lists and case detail. Authorized history may show a minimized record of the exclusion.",
      "An unresolved duplicate review can block clinical actions. An excluded case cannot be approved through the clinical review flow.",
    ],
  },
  {
    id: "duplicate",
    title: "Deciding on a possible duplicate",
    summary: "Field comparison and justification",
    steps: [
      "Open Duplicates, choose the article or case view, and open an available pair. Compare the two records and inspect the evidence and its provenance.",
      "Check the reported comparison coverage and any partial or stale evidence. A similarity score helps order candidates and is not a clinical probability.",
      "Confirm the pair as a duplicate or dismiss it as not a duplicate. Enter a justification. For a case pair, use only the exclusion options offered for the current evidence and case status.",
      "The decision is recorded and outstanding review obligations are rechecked. A required pause can resume when its obligations are satisfied. Confirming a pair does not merge or delete records automatically.",
    ],
  },
  {
    id: "approval",
    title: "Approving a report",
    summary: "Draft report, justification and Word report download",
    steps: [
      "Open an eligible case and use its draft report to inspect the available fields and supporting evidence. Edit the fields offered by the form. You can save the draft to continue later or proceed directly to confirmation with your current edits.",
      "Resolve blocking duplicate reviews. Check any coverage disclosure and acknowledge it where required. Provide the required justification and complete the confirmation and attestation steps shown by the form.",
      "Approval is available only through the enabled synthetic clinical approval path and its case and environment checks. Neither demo role can override them.",
      "Use the case rejection action with a justification when appropriate. For an approved case, download the Word report when it becomes available. The file is generated separately from the approval.",
    ],
  },
  {
    id: "activity",
    title: "Reading the activity log",
    summary: "Filters, crawler runs and Word/JSON exports",
    steps: [
      "Open Activity log and narrow the authorized records with the available filters and search. Open a search run to read its recorded facts and separately labelled later observations.",
      "Request Word and JSON for a finished run. For a date interval, request a Word export and apply the displayed UTC date bounds.",
      "Follow the capture and artifact states. Download an available format and select its version where offered. Download access is checked again against current visibility.",
      "If an earlier snapshot is no longer available or the page requests a fresh capture, request a new export from the current authorized view.",
    ],
  },
  {
    id: "criteria",
    title: "Proposing a change to the model criteria",
    summary: "New version, test and approval",
    steps: [
      "Not available in the current prototype.",
      "The workflow for proposing, testing and approving a new criteria version has not been implemented for either demo role.",
    ],
  },
];
