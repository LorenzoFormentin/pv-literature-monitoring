# ADR 0017 – Case detail: article, fields with their passages, screening

- Status: accepted, **provisional**; the screens were **not tried in a browser** (see "Verified")
- Date: 2026-12-06
- Ticket: T18

## Context

Plan §9.1 ("Adverse event · detail") asks for the article data (title, authors, journal, year, volume, pages, DOI,
citation link), the passages cited with their page, the case data, the screening reason and a link to the source,
without a PDF viewer. The cases come from T16 (ADR 0015) and the lists from T17 (ADR 0016). Approval, rejection,
duplicates and the Word report stay out (T23, T24): nothing is written by this ticket.

## Decisions

| # | Decision | Why | To change or undo it |
|---|---|---|---|
| 1 | **One read-only endpoint**, `GET /cases/{case_id}`, both roles, **no audit event**, no table, no migration. An id that is not a positive whole number, is larger than the database can hold or does not exist gives the **same 404** with a fixed text ("Case not found"). | A read changes nothing (ADR 0003); an error message must not repeat what was sent or hold patient data. | `detail()` in `app/case_routes.py`. |
| 2 | **Answer:** `case` (type, status, priority, seriousness, day zero, rejection reason only when rejected), `article` (with its journal and the origin of its source), `fields`, `passages`, `screening` (or null). Code in `app/case_detail.py`: three statements (case with article, fields with their values, latest screening), never one per field. | The page needs all of it at once. | – |
| 3 | **Fields.** Every **active** field of `case_schema` is listed in the order of the form, with the value the case has, grouped by the **section names of the schema, which are the Figma's** (Patient, Suspect…). A field switched off in the schema is hidden (the cases keep its value). A field with no value is shown **empty ("Not reported")**, never filled, and cites nothing. The value is the **operator's if there is one, else the model's**; when the operator changed it the answer says `edited` and keeps the model's value, and the screen shows "Edited" and "Model proposed: …". Nothing edits yet, so this stays unused until T24. A value that is not text (not expected) is shown as JSON text (`TODO(info-mancante)`: final field types). | ADR 0015: the value always has its passage; the operator must see what the model proposed. | `_fields()`. |
| 4 | **Passages.** The text, page and position are those stored in the case (ADR 0015), not read again from the extracted file. A block cited by several fields is **one passage**, numbered from 1 in the order of the form, with the keys of the fields that cite it (`used_by`). Pages come from the locations; **an HTML source has none, so the screen says "Position n"**. A stored passage that is malformed is skipped. | One quote per block; the case stays readable if the article is extracted again. | `_blocks()`. |
| 5 | **Field → passage link.** Each field shows its passages as references `[1] [2]` that go to the passage below on the same page (a plain `#passage-n` anchor, highlighted with `:target`, no script). Each passage says which fields it is used for. | Required by the plan (T18). | `CaseDataCard`, `PassagesList`. |
| 6 | **Deviation from the Figma (screen 05).** The Figma shows the passages labelled **"Patient / Suspect active substance / Event"**. Here a passage is labelled by **the fields that cite it** ("[2] Page 3 · Active substance, Reported term"), and a **"Case data" card** is added with the values and the references. **Reason:** the plan asks for the link field → passage, which needs a label per field and a place where the values are shown. The Figma's section names stay as the grouping of the fields. | Plan over Figma where they differ (as for T17). | Ask the designers; the labels are one line in `PassagesList`. |
| 7 | **MedDRA preferred term** is a field with `derived_from`: it is shown with **"Model proposal · to confirm"** and the passages of the reported term (ADR 0015). **Seriousness and criterion** are fields like the others. The seriousness in the header and in the Record card is **read from the field** (the source of truth, ADR 0015) and, only if the field is missing or not a closed value, from the column `cases.seriousness`. | ADR 0015 decision 3. | `load_detail()`. |
| 8 | **Article data missing** (null columns) is shown as **"Not stated"**. Not stored at all: **the abstract** (the card says "Abstract not available", `TODO(info-mancante)` on where to keep it) and **the issue** (only the volume under "Volume · issue"). **Retrieved** is `discovered_at` in UTC, "by the crawler". The journal line is the journal and the origin of the **source of this article** ("Journal · subscription"). | Nothing invented. | Add the columns (new migration) when the scraper provides them. |
| 9 | **Links.** The DOI opens `https://doi.org/<doi>` only if it starts with `10.` (a resolver address already in the column is removed first); the citation and source links are shown **only if they start with `http://` or `https://`** and have no spaces or control characters. The backend decides and the frontend checks again. Links open in a new tab without referrer. | Addresses come from scraped pages: a `javascript:` address must never become a link. | `safe_url()`, `doi_of()`, `lib/caseDetail.ts`. |
| 10 | **Screening ("Why it was flagged")** is the **latest** `screening_results` row of the article: the model's reason, with criteria, prompt and model in small print. No result: "No screening result recorded". The passages of the screening are **not** shown: the passages shown are those of the case. | Plan: reason and versions. | – |
| 11 | **Buttons and routes until T24.** On a real case **Reject and Approve are both `PendingButton`s** (disabled, "Available in a later release"), shown only for `to_be_reviewed` and `in_progress`. `/approve`, `/approved` and `/duplicates/:id` keep a **notice** with a button "Open the case detail" for whoever arrives from an address; they write nothing. The sample records keep their sample pages and the reject dialog. | Nothing is written before T24; the Figma buttons stay visible. | Replace the `PendingButton`s and remove the guards (`RealCaseGuard`) when T23 and T24 read the case. |
| 12 | **`possible_duplicate`** shows the same detail with its type and a notice that the comparison arrives with T23. **Excluded cases** show the same data with no buttons, and the rejection reason when rejected. | The detail must open whatever the list links to. | – |
| 13 | **Sample data only for sample ids.** `/adverse-events/<number>` reads the API; `/adverse-events/AE-0026` keeps the sample page. A real case never shows a sample record (ADR 0016, decision 14, narrowed: the guard now covers only the three routes above). | Sample ids look like real ones. | – |
| 14 | **Oversight of T17 corrected, in its own commit** ("T18: fix the sample data banner of the real pages"): the top bar flagged as "Sample data" every page not in a short list, so also the list of T17 and the pages of a real case. Now `/adverse-events` and the pages of a real case (a number in the address) are not flagged, and the breadcrumb shows `AE-0029` for case 29. **Undo it alone** by reverting that commit. | A page that reads the API must not say it is a sample. | `lib/breadcrumbs.ts`. |

## Open points

- **The abstract and the issue** are not stored; the Figma shows both.
- **Patient data are shown to both roles** and kept in `case_fields`: the retention and erasure rule is still
  undefined (plan §12).
- **The model's reason** of the screening can hold patient identifiers (ADR 0014); it is shown as stored.
- **Designers:** passages labelled by field and the "Case data" card (decision 6).
- **A case with no passage** at all (every field empty) shows "No passage is cited".
- **`no_case_found`** articles are in no list, so they cannot be opened (ADR 0015, 0016).

## Verified (2026-12-06, Windows)

- Backend: tests on PostgreSQL for both roles and 401, the 404 of ten kinds of unusable ids (and its fixed body), case,
  article and origin, order of the fields, empty fields, shared passages with pages and `used_by`, HTML passages,
  operator over model, non-text value, seriousness from field then column, field switched off, malformed passages,
  latest screening, null article data, unsafe addresses and DOIs, duplicate and excluded states, no audit event and a
  fixed number of statements.
- Frontend: lint, types, unit tests of `lib/caseDetail` and of the banner rule.
- Throwaway container stack with a test case (removed after): the detail through the frontend proxy with shared
  passages and the MedDRA proposal, 404 for a missing and for a non-numeric id, 401 without a session.

**Not verified:** **the screens in a browser** (no browser was available: layout, the references and the highlight of
the passage, loading and error states, the disabled buttons, the notices); macOS; arm64 images.
