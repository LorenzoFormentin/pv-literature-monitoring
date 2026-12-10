# ADR 0035: Demo video of the prototype

Date: 2026-12-10. Status: accepted (requester's request outside the plan).

## Context

The final presentation needs a short silent video of the app, with Italian on-screen texts, showing only the real
interface.

## Decision

- Footage comes from the demo stack `lm-demo` (invented data, no scraper, no model key).
- `tests/demo/capture.ts` drives Chrome frame by frame and blocks every request that changes data, except the
  approval and the duplicate decision named on the command line.
- The montage is an OpenMotion (HyperFrames) project in `tests/demo/openmotion/`.
- OpenMotion, its `puppeteer-core` and GSAP, and FFmpeg stay local tools of whoever makes the video. The
  application gets no new dependency.
- The Italian texts are an exception to "everything in English", limited to the video.
- Videos, screenshots and assembled assets are not committed.

## Consequences

The repository alone cannot rebuild the video: it needs those local tools and a new capture on a freshly loaded
demo stack. A change of the interface can break the selectors and the framing.
