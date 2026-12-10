# T34: what the Clinical Teal prototype shows and the app does not have

T34 changed graphics only (ADR 0034). None of the items below is implemented; each needs a decision and a ticket.
The list comes from reading the prototype and comparing it with the app on invented demo data.

| Screen | In the prototype, not in the app |
|---|---|
| Shell | Global search in the top bar · count of pending duplicates in the sidebar · user name, email and team · "Switch role" and "Account settings" in the user menu · toast messages |
| Dashboard | "Review next case" button · subtitle with date and cases waiting · six clickable status tiles, including both excluded states · list of duplicate pairs with similarity and "Compare" · "Latest search runs" list · source error banner with "Open sources" · age of each queue item ("x d ago") |
| Adverse events | Working CSV export (the app button is disabled) · multi-select filters, including journal and substance · bar of removable active filters · expandable rows with the cases inside journal and article views · "Top priority" columns · numbered pagination |
| Case detail | Confidence percentage · model and criteria version panel in readable form · highlighted words inside passages with Patient, Substance and Event tags, with column and paragraph · source viewer with the retrieved pages · abstract (not stored) · "Confirm seriousness" on this page · priority explanation tooltip · preset rejection reasons · similarity percentage in the duplicate banner · source error banner |
| Draft report | Source chip with inline quote on each field · "Edited" mark and "Restore AI value" · autosave · "To confirm" checklist of required fields · side approval panel that stays in view · fixed form sections with the values shown as editable inputs (the app shows a status selector per field) |
| Approved report | "Next case" · file name · name of the approver |
| Duplicates | Tabs "To be reviewed / Confirmed / Not duplicates" · similarity bar · priority, seriousness and day zero columns |
| Comparison | "Same / Similar / Different" and weight next to each value · one large weighted score · explanation of the match in plain words |
| Activity log | Actor names · "Read only" badge · the prototype's filter set · separate Word and JSON buttons · CSV export |
| Settings | Saved notification preferences (disabled in the app) · lock icon on tabs a User cannot open · substances as removable chips · frequency presets · working version table with "Compare versions" and "Propose change" · "Check now" and failed-check banners for sources · "Add source" as a side drawer (a dialog in the app) |
| Help | A sixth guide · "Topic" selector in the problem report |

## Seen in the app while checking, not changed (not graphics)

- The draft report and the comparison show stored codes such as `not_serious` and `other_serious` instead of labels.
- Some system sentences are technical or ungrammatical ("AE-0006 await duplicate review", "disabled").
- The browser asks for `/favicon.ico`, which does not exist.
- Review against the Web Interface Guidelines: forms do not warn before leaving with unsaved changes, errors do not
  move the focus to the field, and several text fields have no `autocomplete`.
