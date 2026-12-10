// Records the demo video clips from the demo stack (infra/README.md, "Demo data"). See README.md here.
//
//   DEMO_PASSPHRASE=... node tests/demo/capture.ts                      read-only scenes
//   DEMO_PASSPHRASE=... node tests/demo/capture.ts --approve=<case> --pair=<pair> --exclude=<case>
//   ... --only=04-event-detail,07-duplicates                            re-record some scenes
//   ... --rehearse                                                      block even the named writes
//
// Frames are screenshotted one by one, so cursor, scroll and typing speed are exact at 30 fps.
import { execFileSync } from "node:child_process";
import {
  copyFileSync,
  existsSync,
  mkdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { createRequire } from "node:module";
import { homedir } from "node:os";
import path from "node:path";
import { parseArgs } from "node:util";

const BASE = process.env.DEMO_BASE_URL ?? "http://localhost:55180";
const ROOT = path.resolve(import.meta.dirname, "../..");
const OUT = path.join(ROOT, "videos");
const SIZE = { width: 1920, height: 1080 };
const FPS = 30;

// puppeteer-core comes from the local OpenMotion checkout: no new dependency in this repository.
const openMotion =
  process.env.OPENMOTION_HOME ??
  path.join(homedir(), ".local/share/open-motion");
const puppeteer = createRequire(path.join(openMotion, "package.json"))(
  "puppeteer-core",
);

const { values: args } = parseArgs({
  options: {
    only: { type: "string" },
    approve: { type: "string" },
    pair: { type: "string" },
    exclude: { type: "string" },
    rehearse: { type: "boolean" },
  },
});

type Rect = { x: number; y: number; width: number; height: number };
type Hotspot = Rect & {
  clip: string;
  still: string | null;
  t_ms: number;
  label: string;
};

const hotspots: Hotspot[] = [];
const clips: { name: string; duration_ms: number }[] = [];
const blocked: string[] = [];
/** Requests that may change data. Empty unless a scene names the record it acts on. */
let allowed: RegExp[] = [];
let page: any;
let clip = "";
let frames = 0;
let still: string | null = null;
const cursor = { x: 1100, y: 760 };

const sleep = (ms: number) => new Promise((done) => setTimeout(done, ms));
const framePath = (n: number) =>
  path.join(OUT, ".frames", clip, `${String(n).padStart(5, "0")}.jpg`);
const toFrames = (ms: number) => Math.max(1, Math.round((ms / 1000) * FPS));

/** The only overlay: a pointer, with a ring while the button is pressed. */
function installCursor() {
  const draw = () => {
    if (document.getElementById("demo-cursor")) return;
    const node = document.createElement("div");
    node.id = "demo-cursor";
    node.style.cssText =
      "position:fixed;left:0;top:0;z-index:2147483647;pointer-events:none";
    node.innerHTML =
      '<div style="position:absolute;left:-22px;top:-22px;width:44px;height:44px;border-radius:50%;' +
      'background:rgba(2,120,189,.28);border:2px solid #0278BD;display:none"></div>' +
      '<svg width="30" height="30" viewBox="0 0 24 24" style="position:absolute;left:-6px;top:-3px">' +
      '<path d="M5 2.5v17l4.4-4.2 2.8 6.4 3-1.3-2.8-6.3h6.1z" fill="#0F172A" stroke="#fff" ' +
      'stroke-width="1.4" stroke-linejoin="round"/></svg>';
    document.documentElement.append(node);
  };
  (window as any).__cursor = (x: number, y: number, pressed: boolean) => {
    draw();
    const node = document.getElementById("demo-cursor")!;
    node.style.transform = `translate(${x}px,${y}px)`;
    (node.firstElementChild as HTMLElement).style.display = pressed
      ? "block"
      : "none";
  };
}

const paintCursor = (pressed = false) =>
  page.evaluate(
    (x: number, y: number, p: boolean) => (window as any).__cursor(x, y, p),
    cursor.x,
    cursor.y,
    pressed,
  );

async function shoot() {
  await page.screenshot({ path: framePath(frames), type: "jpeg", quality: 95 });
  frames += 1;
}

/** Holds the current picture. Re-shoots a few times first, so short UI transitions are kept. */
async function hold(ms: number) {
  const total = toFrames(ms);
  const live = Math.min(total, 6);
  for (let i = 0; i < live; i++) await shoot();
  for (let i = live; i < total; i++) {
    copyFileSync(framePath(frames - 1), framePath(frames));
    frames += 1;
  }
}

async function settle() {
  await page.waitForNetworkIdle({ idleTime: 400, timeout: 15_000 });
  await sleep(250);
}

/** Rectangle covering everything the function returns, in CSS pixels of the viewport. */
async function rectOf(find: string, ...params: unknown[]): Promise<Rect> {
  const rect = await page.evaluate(
    (source: string, values: unknown[]) => {
      const text = (e: Element) => (e.textContent ?? "").trim();
      const all = (css: string) => [...document.querySelectorAll(css)];
      const found = new Function("all", "text", "args", source)(
        all,
        text,
        values,
      );
      const boxes = [found]
        .flat()
        .filter(Boolean)
        .map((e: Element) => e.getBoundingClientRect());
      if (!boxes.length) return null;
      const left = Math.min(...boxes.map((b) => b.left));
      const top = Math.min(...boxes.map((b) => b.top));
      return {
        x: Math.round(left),
        y: Math.round(top),
        width: Math.round(Math.max(...boxes.map((b) => b.right)) - left),
        height: Math.round(Math.max(...boxes.map((b) => b.bottom)) - top),
      };
    },
    find,
    params,
  );
  if (!rect) throw new Error(`${clip}: nothing matches ${find} ${params}`);
  return rect;
}

// Finders, run inside the page.
const button = (name: string) =>
  rectOf(
    "return all('button, a').find(e => (e.getAttribute('aria-label') ?? text(e)) === args[0])",
    name,
  );
const card = (heading: string) =>
  rectOf(
    "const h = all('h2, h3').find(e => text(e) === args[0] && e.closest('main'));" +
      "let n = h; while (n && n.parentElement && n.getBoundingClientRect().height < 120) n = n.parentElement; return n",
    heading,
  );
const tile = (label: string) =>
  rectOf(
    "return all('main a, main button').find(e => text(e).startsWith(args[0]) && /\\d$/.test(text(e)))",
    label,
  );
const column = (header: string) =>
  rectOf(
    "const th = all('main table th').find(e => text(e).startsWith(args[0]));" +
      "return [th, ...[...th.closest('table').querySelectorAll('tbody tr')].map(r => r.children[th.cellIndex])]",
    header,
  );
const rowButton = (rowText: string, name: string) =>
  rectOf(
    "const row = all('main tbody tr').find(r => r.children[0].textContent.includes(args[0]));" +
      "return [...row.querySelectorAll('a, button')].find(e => text(e) === args[1])",
    rowText,
    name,
  );
const css = (selector: string) => rectOf("return all(args[0])[0]", selector);
const labelled = (label: string) =>
  rectOf(
    "const l = all('label').find(e => text(e).startsWith(args[0]));" +
      "return l.control ?? l.querySelector('input, select, textarea')",
    label,
  );

function mark(label: string, rect: Rect) {
  hotspots.push({
    clip,
    still,
    t_ms: Math.round((frames / FPS) * 1000),
    label,
    ...rect,
  });
}

/** A 2x screenshot of the current state; later marks point to it. */
async function takeStill(name: string, withCursor = false) {
  const file = `${clip}-${name}.png`;
  await page.evaluate(
    (show: boolean) =>
      (document.getElementById("demo-cursor")!.style.display = show
        ? ""
        : "none"),
    withCursor,
  );
  await page.setViewport({ ...SIZE, deviceScaleFactor: 2 });
  await sleep(300);
  await page.screenshot({ path: path.join(OUT, "stills", file) });
  await page.setViewport({ ...SIZE, deviceScaleFactor: 1 });
  await page.evaluate(
    () => (document.getElementById("demo-cursor")!.style.display = ""),
  );
  await sleep(300);
  still = file;
}

async function move(rect: Rect, ms = 800) {
  const from = { ...cursor };
  const to = {
    x: rect.x + Math.min(rect.width / 2, 160),
    y: rect.y + rect.height / 2,
  };
  const steps = toFrames(ms);
  for (let i = 1; i <= steps; i++) {
    const t = i / steps;
    const eased = t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2;
    cursor.x = from.x + (to.x - from.x) * eased;
    cursor.y = from.y + (to.y - from.y) * eased;
    await page.mouse.move(cursor.x, cursor.y);
    await paintCursor();
    await shoot();
  }
}

/** Move, pause, press, release, wait for the app, pause. */
async function click(rect: Rect, label: string, after = 700) {
  await move(rect);
  mark(label, rect);
  await hold(300);
  await paintCursor(true);
  await hold(150);
  await page.mouse.click(cursor.x, cursor.y);
  await paintCursor();
  await settle();
  await paintCursor();
  await hold(after);
}

/** Constant-speed scroll. */
async function scrollTo(target: number, pixelsPerSecond = 450) {
  const { from, max } = await page.evaluate(() => ({
    from: window.scrollY,
    max: document.documentElement.scrollHeight - window.innerHeight,
  }));
  const to = Math.max(0, Math.min(target, max));
  if (Math.abs(to - from) < 2) return;
  const steps = toFrames((Math.abs(to - from) / pixelsPerSecond) * 1000);
  for (let i = 1; i <= steps; i++) {
    await page.evaluate(
      (y: number) => window.scrollTo(0, y),
      from + ((to - from) * i) / steps,
    );
    await shoot();
  }
}

/** About 45 ms per key. */
async function type(text: string) {
  const start = frames;
  let keys = 0;
  for (const char of text) {
    await page.keyboard.type(char);
    keys += 1;
    while (frames - start < Math.round((keys * 45 * FPS) / 1000)) await shoot();
  }
}

async function open(route: string, scroll = 0) {
  await page.goto(BASE + route, { waitUntil: "networkidle0" });
  await page.evaluate((y: number) => window.scrollTo(0, y), scroll);
  await page.mouse.move(cursor.x, cursor.y);
  await paintCursor();
  await settle();
}

function encode(name: string) {
  const input = [
    "-y",
    "-v",
    "error",
    "-framerate",
    String(FPS),
    "-i",
    path.join(OUT, ".frames", name, "%05d.jpg"),
  ];
  const ffmpeg = process.env.FFMPEG_PATH ?? "ffmpeg";
  const target = path.join(OUT, "clips", name);
  execFileSync(ffmpeg, [
    ...input,
    "-c:v",
    "libvpx-vp9",
    "-b:v",
    "0",
    "-crf",
    "24",
    "-row-mt",
    "1",
    "-pix_fmt",
    "yuv420p",
    "-an",
    `${target}.webm`,
  ]);
  execFileSync(ffmpeg, [
    ...input,
    "-c:v",
    "libx264",
    "-crf",
    "16",
    "-preset",
    "slow",
    "-pix_fmt",
    "yuv420p",
    "-movflags",
    "+faststart",
    "-an",
    `${target}.mp4`,
  ]);
}

type Scene = { run: () => Promise<void>; needs?: string[]; writes?: RegExp[] };

const scenes: Record<string, Scene> = {
  "01-dashboard": {
    async run() {
      await open("/");
      await takeStill("overview");
      await hold(800);
      mark("card To be reviewed", await tile("To be reviewed"));
      mark("card In progress", await tile("In progress"));
      mark("card Approved this week", await tile("Approved this week"));
      mark("riquadro Latest search run", await card("Latest search run"));
      await hold(4000);
    },
  },
  "02-notifications": {
    async run() {
      await open("/");
      await hold(700);
      const bell = await css('[aria-label^="Notifications"]');
      await click(bell, "campanella notifiche", 500);
      await takeStill("panel");
      mark(
        "pannello notifiche unread",
        await rectOf(
          "const h = all('h2').find(e => text(e) === 'Notifications');" +
            "let n = h; while (n.getBoundingClientRect().height < 300) n = n.parentElement; return n",
        ),
      );
      await hold(2500);
    },
  },
  "03-work-queue": {
    async run() {
      await open("/");
      const bell = await css('[aria-label^="Notifications"]');
      await page.mouse.click(bell.x + bell.width / 2, bell.y + bell.height / 2);
      cursor.x = bell.x + bell.width / 2;
      cursor.y = bell.y + bell.height / 2;
      await paintCursor();
      await settle();
      await hold(500);
      await click(bell, "chiusura notifiche", 400);
      await takeStill("queue");
      const table = await css("main table");
      await move({ ...table, y: table.y + table.height + 60, height: 1 }, 700);
      mark("Work queue", table);
      await hold(1500);
      mark("colonna Status", await column("Case and status"));
      await hold(1500);
      mark("colonna Priority", await column("Priority"));
      await hold(1800);
    },
  },
  "04-event-detail": {
    async run() {
      await open("/");
      await hold(600);
      await click(
        await button("AE-0001"),
        "primo caso da revisionare AE-0001",
        900,
      );
      await takeStill("passages");
      mark("riquadro Relevant passages", await card("Relevant passages"));
      for (const n of [0, 1, 2])
        mark(
          `passaggio ${n + 1}`,
          await rectOf("return all('main figure')[args[0]]", n),
        );
      await hold(1800);
      await scrollTo(10_000, 120);
      await hold(1200);
    },
  },
  "05-open-draft": {
    async run() {
      await open("/adverse-events/1", 10_000);
      await hold(500);
      await scrollTo(0, 250);
      await takeStill("actions");
      mark("bottone Reject", await button("Reject"));
      mark("bottone Approve", await button("Approve"));
      await hold(1200);
      await click(await button("Approve"), "click su Approve", 900);
      await takeStill("draft-top");
      mark("scheda precompilata", await css("main fieldset"));
      await hold(600);
      const select = await page.$("main fieldset select");
      const middle = await select.evaluate(
        (e: Element) =>
          e.getBoundingClientRect().top + window.scrollY - window.innerHeight / 2,
      );
      await scrollTo(middle, 500);
      await hold(300);
      const box = await css("main fieldset select");
      await move(box);
      await takeStill("seriousness", true);
      mark("tendina Seriousness", box);
      // The native option list is drawn by the operating system and cannot be captured:
      // the values are stepped through in the closed control. Nothing is saved.
      const { current, options } = await select.evaluate(
        (e: HTMLSelectElement) => ({
          current: e.value,
          options: [...e.options].map((o) => o.value),
        }),
      );
      for (const value of [...options.filter(Boolean), current]) {
        await select.select(value);
        await sleep(100);
        await paintCursor();
        await hold(280);
      }
      await hold(600);
      await scrollTo(10_000, 500);
      await hold(800);
    },
  },
  "07-duplicates": {
    async run() {
      await open("/");
      await hold(500);
      const nav = await button("Duplicates");
      mark("Duplicates nella sidebar", nav);
      await click(nav, "click su Duplicates", 700);
      await takeStill("list");
      mark("lista dei possibili duplicati", await css("main table"));
      await hold(1200);
      mark("colonna Possible match", await column("Possible match"));
      await hold(1200);
      const compare = await rowButton("AE-0005", "Compare");
      mark("bottone Compare", compare);
      await click(compare, "click su Compare", 900);
      await takeStill("compare");
      mark("tabella di confronto", await css("main table"));
      mark("riquadro Similarity", await card("Similarity"));
      await hold(2500);
    },
  },
  "08-decision": {
    needs: ["pair", "exclude"],
    writes: [new RegExp(`/api/duplicates/case/${args.pair}/decisions$`)],
    async run() {
      await open(`/duplicates/case/${args.pair}`);
      await takeStill("decision");
      mark("riquadro Your decision", await card("Your decision"));
      await hold(600);
      await click(
        await labelled("Justification"),
        "campo Justification",
        200,
      );
      await type(
        "Both records refer to the same adverse event in the same patient",
      );
      await hold(700);
      const box = await labelled("Case to exclude");
      await move(box);
      mark("tendina Case to exclude", box);
      const select = await page.$("aside select");
      for (const value of await select.evaluate((e: HTMLSelectElement) =>
        [...e.options].map((o) => o.value),
      )) {
        await select.select(value);
        await sleep(100);
        await hold(400);
      }
      await select.select(args.exclude!);
      await sleep(100);
      await hold(700);
      const no = await button("Not a duplicate");
      await move(no, 600);
      mark("bottone Not a duplicate", no);
      await hold(500);
      const yes = await button("Mark as duplicate");
      await move(yes, 600);
      await takeStill("ready", true);
      await click(yes, "bottone Mark as duplicate", 900);
      await takeStill("done");
      await hold(2000);
    },
  },
  "06-approve": {
    needs: ["approve"],
    writes: [new RegExp(`/api/cases/${args.approve}/approve$`)],
    async run() {
      await open(`/adverse-events/${args.approve}/approve`);
      await hold(500);
      const reason = await labelled("Justification");
      await click(reason, "campo Justification", 200);
      await type("Case reviewed and supported by the source article");
      await hold(500);
      await click(
        await labelled("I have reviewed"),
        "spunta I have reviewed",
        400,
      );
      await click(
        await button("Confirm approval"),
        "primo Confirm approval",
        800,
      );
      // Normally the first press only discloses the deduplication coverage, to be acknowledged.
      if (!page.url().endsWith("/approved")) {
        await takeStill("coverage", true);
        await click(
          await labelled("I acknowledge"),
          "spunta I acknowledge",
          500,
        );
        await click(
          await button("Confirm approval"),
          "bottone Confirm approval",
          1200,
        );
      }
      await takeStill("approved");
      mark("risultato approvazione", await css("main"));
      await hold(2000);
    },
  },
  "09-activity-log": {
    needs: ["approve", "pair"],
    async run() {
      await open("/");
      await hold(500);
      await click(await button("Activity log"), "click su Activity log", 800);
      await takeStill("log");
      await scrollTo(10_000, 600);
      await scrollTo(0, 600);
      await hold(500);
      mark("riga più recente", await css("main tbody tr"));
      await hold(2000);
    },
  },
};

/** One tab per scene: nothing pending from a previous scene can stall the next one. */
async function newTab(browser: any) {
  page = await browser.newPage();
  await page.evaluateOnNewDocument(installCursor);
  // Leaving the draft with unsaved values asks for confirmation: leave, nothing is saved.
  page.on("dialog", (dialog: any) => void dialog.accept());
  await page.setRequestInterception(true);
  page.on("request", (request: any) => {
    const method = request.method();
    if (method === "GET" || allowed.some((p) => p.test(request.url())))
      return void request.continue();
    blocked.push(`${clip}: ${method} ${request.url()}`);
    void request.abort();
  });
}

async function main() {
  const passphrase = process.env.DEMO_PASSPHRASE;
  if (!passphrase) throw new Error("Set DEMO_PASSPHRASE");
  const only = args.only?.split(",");
  const selected = Object.entries(scenes).filter(
    ([name, scene]) =>
      (!only || only.includes(name)) &&
      (scene.needs ?? []).every((key) => args[key as keyof typeof args]),
  );
  for (const dir of ["clips", "stills"])
    mkdirSync(path.join(OUT, dir), { recursive: true });

  const browser = await puppeteer.launch({
    channel: "chrome",
    headless: true,
    defaultViewport: { ...SIZE, deviceScaleFactor: 1 },
    args: ["--hide-scrollbars", "--lang=en-GB"],
  });
  try {
    // Sign in on a page that is never recorded: the passphrase is never on screen.
    const signIn = await browser.newPage();
    await signIn.goto(`${BASE}/sign-in`, { waitUntil: "networkidle0" });
    const status = await signIn.evaluate(
      async (value: string) =>
        (
          await fetch("/api/auth/login", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ passphrase: value, role: "user" }),
          })
        ).status,
      passphrase,
    );
    if (status >= 300) throw new Error(`Sign-in failed (${status})`);
    await signIn.close();

    for (const [name, scene] of selected) {
      clip = name;
      frames = 0;
      still = null;
      allowed = args.rehearse ? [] : (scene.writes ?? []);
      cursor.x = 1100;
      cursor.y = 760;
      mkdirSync(path.join(OUT, ".frames", name), { recursive: true });
      await newTab(browser);
      await scene.run();
      await page.close();
      encode(name);
      rmSync(path.join(OUT, ".frames", name), { recursive: true });
      clips.push({ name, duration_ms: Math.round((frames / FPS) * 1000) });
      console.log(`${name}: ${(frames / FPS).toFixed(1)} s`);
    }
  } finally {
    await browser.close();
    save();
  }
  if (blocked.length)
    throw new Error(`Blocked write requests:\n${blocked.join("\n")}`);
}

/** Keeps the entries of scenes that were not recorded in this run. */
function save() {
  const file = path.join(OUT, "hotspots.json");
  const old = existsSync(file)
    ? JSON.parse(readFileSync(file, "utf8"))
    : { clips: [], hotspots: [] };
  const done = new Set(clips.map((c) => c.name));
  writeFileSync(
    file,
    JSON.stringify(
      {
        viewport: SIZE,
        fps: FPS,
        clips: [
          ...old.clips.filter((c: { name: string }) => !done.has(c.name)),
          ...clips,
        ].sort((a, b) => a.name.localeCompare(b.name)),
        hotspots: [
          ...old.hotspots.filter((h: Hotspot) => !done.has(h.clip)),
          ...hotspots.filter((h) => done.has(h.clip)),
        ].sort((a, b) => a.clip.localeCompare(b.clip) || a.t_ms - b.t_ms),
      },
      null,
      2,
    ) + "\n",
  );
}

await main();
