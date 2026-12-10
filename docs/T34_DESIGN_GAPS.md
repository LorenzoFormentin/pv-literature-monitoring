# T34: what the Clinical Teal prototype shows and the app does not have

T34 applied the look, and the structure and logic of the prototype where the API allows (ADR 0034). None of the items
below is implemented; each needs a decision and a ticket.
The list comes from reading the prototype and comparing it with the app on invented demo data.

| Screen | In the prototype, not in the app | What it needs |
|---|---|---|
| Shell | Global search · count of pending duplicates in the sidebar · user name, email, team · "Switch role", "Account settings" · toast messages | Search API, individual identity |
| Dashboard | "Excluded – rejected" tile · several search runs with counts of cases and duplicates (only the latest is shown) · source error banner with "Open sources" | API |
| Adverse events | CSV export (button disabled) · multi-select filters, journal and substance filters · bar of active filters · expandable rows · "Top priority" columns · numbered pagination | API (filters take one value; an export must be audited) |
| Case detail | Confidence · source viewer with the retrieved pages · abstract · column and paragraph of a passage · similarity and number of the matching case in the banner · who rejected and when · source error banner | Data not stored or not exposed |
| Report draft | Autosave | Requester decision (ADR 0034, row 10) |
| Approved report | File name · name of the approver (only the demo role) | API, identity |
| Duplicates | Tabs "Confirmed" and "Not duplicates" · similarity bar · priority, seriousness and day zero columns | API lists pending pairs only (tabs); the rest is not done |
| Comparison | A weighted score on demo data (the shipped policy has no weights) | T28b |
| Activity log | Actor names · "Read only" badge · the prototype's filters · separate Word and JSON buttons · CSV export | Identity, API; the buttons are not done |
| Settings | Saved notification preferences · lock icons on tabs · substances as chips · frequency presets · working criteria versions · "Check now" and failed checks · "Add source" as a drawer | API; lock icons, chips and drawer are not done |
| Help | A sixth guide · "Topic" selector in the problem report | Content, API |

## Seen in the app while checking, not changed (not graphics)

- The closed "All extracted fields" list of the case detail shows stored codes such as `not_serious`.
- Some system sentences are technical or ungrammatical ("AE-0006 await duplicate review", "disabled").
- The browser asks for `/favicon.ico`, which does not exist.
- Review against the Web Interface Guidelines: the draft warns before closing the tab but not before an in-app link,
  errors do not move the focus to the field, and several text fields have no `autocomplete`.
