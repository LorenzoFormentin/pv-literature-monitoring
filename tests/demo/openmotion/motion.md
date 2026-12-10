# Motion notes: Literature Monitoring demo

59.8 s, 1920x1080, 30 fps, silent (the presenter speaks over it). On-screen texts are in Italian because the
presentation is; everything else stays in English.

## Rules

- Only real footage and screenshots of the app. No rebuilt or invented screens, features or data.
- One idea per shot. One text at a time, 7-8 words at most, shown after the action it refers to.
- Hard cuts between scenes. Short, soft zooms; a spotlight (rest dimmed) for wide rows and columns.
- Video is zoomed up to 1.25x. For a stronger zoom, cut to the matching 2x still and zoom that.
- Colours of the app (`#063a50`, `#0a6c8e`, white); yellow `#FFE600` only as a small mark. Font: Inter Tight.
- The last frame stays still for more than one second.

Pacing and camera ideas follow the OpenMotion catalogue template "Claude Design - prototypes and slides by chat".
None of its content or assets is used; the catalogue does not allow copying it as a project.

## Scenes

| File | Start (s) | Length (s) | Text |
|---|---|---|---|
| `s00-intent` | 0.0 | 3.2 | Ogni settimana l'AI legge la letteratura locale |
| `s01-dashboard` | 3.2 | 4.0 | Il lavoro arriva già pronto |
| `s02-notifications` | 7.2 | 3.5 | Subito ciò che richiede attenzione |
| `s03-work-queue` | 10.7 | 4.6 | Casi ordinati per priorità |
| `s04-case-detail` | 15.3 | 5.4 | Ogni dato rimanda alla fonte |
| `s05-draft` | 20.7 | 6.7 | Scheda precompilata, modificabile |
| `s06-approve` | 27.4 | 10.0 | L'ultima parola è dell'operatore |
| `s07-duplicates` | 37.4 | 7.2 | Il sistema propone un possibile duplicato |
| `s08-decision` | 44.6 | 8.6 | Decide l'operatore, con motivazione |
| `s09-activity-log` | 53.2 | 3.8 | Ogni azione resta tracciata |
| `s10-closing` | 57.0 | 2.8 | Meno lavoro ripetitivo. Più controllo. |

## Editing

One file per scene in `compositions/`; start and length of each scene are in `index.html` (moving one means
moving the following ones). Inside a scene: clip speed is `data-playback-rate`, trim is `data-media-start`,
camera moves and text timing are in the script at the end of the file.
