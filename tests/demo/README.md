# Demo video

`capture.ts` records the app; `openmotion/` is the editable montage (HyperFrames format, see
`openmotion/motion.md`). Videos, screenshots and assets are not in git.

## Capture

`capture.ts` records the clips of the demo video from the **demo stack** (invented data, `infra/README.md`,
"Demo data"). Never point it at the DEV stack.

It needs Node 22.18+, Google Chrome, FFmpeg and a local OpenMotion source checkout, which provides
`puppeteer-core` (`OPENMOTION_HOME`, default `~/.local/share/open-motion`). Nothing is added to this repository.

```sh
export DEMO_PASSPHRASE=...   # the one in infra/.env.demo; never written anywhere
node tests/demo/capture.ts                                          # read-only scenes
node tests/demo/capture.ts --pair=<case pair> --exclude=<case id>   # also the duplicate decision
node tests/demo/capture.ts --approve=<case id> --pair=<case pair> --exclude=<case id>
node tests/demo/capture.ts --only=04-event-detail                   # one scene again
```

Output, all in `videos/` (not in git): `clips/NN-name.webm|mp4` (1920x1080, 30 fps, no audio),
`stills/NN-name-*.png` (2x) and `hotspots.json` (for each highlight: clip, still, time in ms, rectangle in CSS
pixels, label in Italian).

- Every request that changes data is blocked. Only the approval or the decision named on the command line passes.
- `--rehearse` blocks those too: it checks a scene up to the first write before the one real take.
- The decision and the approval change the demo data: to record them again, reset and reload the demo stack.
- Record the decision **before** the approval of the same case: an approved case can no longer be excluded and
  the "Case to exclude" list disappears. The script already runs them in this order.
- The scraper stays off, so no crawl and no model call can happen.

## Montage and export

After a capture, from the repository root (needs `npm ci` in `frontend/` for the font):

```sh
tests/demo/openmotion/prepare.sh
hf="${OPENMOTION_HOME:-$HOME/.local/share/open-motion}/node_modules/hyperframes/bin/hyperframes.mjs"
HYPERFRAMES_NO_TELEMETRY=1 node "$hf" render tests/demo/openmotion -o videos/literature_monitoring_demo.mp4
```

To edit it in the OpenMotion Studio, import the folder as a project. The clips were cut to the timings of one
capture: after a new one, check the trims scene by scene.
