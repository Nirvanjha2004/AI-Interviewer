// Takes screenshots of the real app for the launch video.
// Needs the backend (mock providers, password login) on :8001 and the frontend on :3002.
//   node scripts/capture.mjs
import { execFileSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import puppeteer from "puppeteer-core";

const APP = process.env.APP_URL ?? "http://localhost:3002";
const CHROME = process.env.CHROME ?? "C:/Program Files/Google/Chrome/Application/chrome.exe";
const OUT = resolve("public/shots");
mkdirSync(OUT, { recursive: true });

// A silent "microphone", so the mock speech-to-text never hears a test tone.
const SILENCE = resolve("scripts/silence.wav");
execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "300", SILENCE]);

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const browser = await puppeteer.launch({
  executablePath: CHROME,
  headless: true,
  args: [
    "--use-fake-ui-for-media-stream",
    "--use-fake-device-for-media-stream",
    `--use-file-for-fake-audio-capture=${SILENCE}`,
    "--autoplay-policy=no-user-gesture-required",
  ],
});
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 900, deviceScaleFactor: 2 });
// No "Leave site?" box between steps.
await page.evaluateOnNewDocument(() => {
  window.addEventListener("load", () => (window.onbeforeunload = null));
});
page.on("dialog", (d) => d.accept());

const shot = async (name, opts = {}) => {
  await sleep(opts.wait ?? 900);
  await page.screenshot({ path: `${OUT}/${name}.png`, ...opts.clip && { clip: opts.clip } });
  console.log("shot", name);
};
const clickText = (text, sel = "button, a") =>
  page.evaluate(
    (t, s) => {
      const el = [...document.querySelectorAll(s)].find((e) => e.textContent.trim().includes(t));
      if (!el) throw new Error(`no ${s} with "${t}"`);
      el.click();
    },
    text,
    sel
  );
const go = async (path) => {
  await page.goto(APP + path, { waitUntil: "networkidle0" });
  await page.evaluate(() => window.scrollTo(0, 0));
};
const scrollTo = (sel, offset = 0) =>
  page.evaluate((s, o) => {
    const el = document.querySelector(s);
    window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - o);
  }, sel, offset);

// 1. Landing page
await go("/");
await shot("landing", { wait: 2500 });

// 2. A throwaway account on the in-memory test server
await go("/sign-in");
await clickText("Create one");
await page.type("input[type=email]", "alex.chen@example.test");
await page.type("input[type=password]", randomBytes(9).toString("base64url"));
await clickText("Create account");
await page.waitForFunction(() => location.pathname === "/dashboard");

const strong = [
  "I built a payment retry service in FastAPI at 10k requests a minute, cutting p95 latency by 60% with jitter, token buckets and a circuit breaker.",
  "For traffic spikes I add per-client rate limits, autoscaling async workers and a queue in front of slow calls, watched on p95 dashboards.",
  "In PostgreSQL I added a composite index after reading EXPLAIN ANALYZE, which removed a sequential scan and cut latency 60%.",
  "With Redis I cache hot reads with a TTL and write-through invalidation, so stale data lasts seconds at most; hit rate was about 92%.",
  "The breaker trips when the error rate passes 50% in a 30 second window and half-opens after 20 seconds.",
  "Let's end the interview here, thank you.",
];
const weak = [
  "I worked on backend stuff, mostly APIs.",
  "Not sure, I just made it fast I guess.",
  "We used a database, it was fine.",
  "Caching, yes, we had some.",
  "I don't know the exact numbers.",
  "Let's end the interview here, thank you.",
];

async function interview(answers, { shotRoomAt = -1 } = {}) {
  await go("/prepare");
  await clickText("Try a sample");
  await clickText("Generate prep sheet");
  await page.waitForFunction(() => [...document.querySelectorAll("button")].some((b) => b.textContent.includes("Start interview")));
  if (shotRoomAt >= 0) {
    await scrollTo(".sheet, .prep-sheet, main h2", 90);
    await shot("prepare", { wait: 1200 });
  }
  await clickText("Start interview");
  await page.waitForFunction(() => location.pathname.startsWith("/interview/"));
  await sleep(800);
  await clickText("Start interview");
  const input = 'input[aria-label="Type an answer instead of speaking"]';
  await page.waitForSelector(input);
  let i = 0;
  for (let n = 0; n < 60 && !(await page.$("#debrief")); n++) {
    await sleep(2500);
    const status = await page.evaluate(() => document.querySelector(".status-line")?.textContent ?? "");
    const disabled = await page.$eval(input, (e) => e.disabled).catch(() => true);
    if (disabled || status.includes("speaking") || i >= answers.length) continue;
    await page.click(input);
    await page.type(input, answers[i], { delay: 4 });
    await page.keyboard.press("Enter");
    i++;
    if (i === shotRoomAt) {
      await page.evaluate(() => window.scrollTo(0, 0));
      await sleep(3200); // the interviewer starts its next line
      await shot("room", { wait: 0 });
    }
  }
  await page.waitForSelector("#debrief", { timeout: 60000 });
  await sleep(2500);
}

// 3. A strong interview: prep sheet, the room mid-call, the debrief
await interview(strong, { shotRoomAt: 3 });
await scrollTo("#debrief", 24);
await shot("debrief", { wait: 2500 });

// 4. A weak one, so the dashboard has a trend and notes to work on
await interview(weak);

// 5. Dashboard and notebook
await go("/dashboard");
await shot("dashboard", { wait: 2500 });
await scrollTo(".board, [aria-label='Working on']", 140);
await shot("notebook", { wait: 1200 });

// 6. Saved debrief, answer by answer
await page.evaluate(() => document.querySelector(".row-link")?.click());
await page.waitForFunction(() => location.pathname.startsWith("/interviews/"));
await sleep(1500);
await clickText("Answer by answer", "[role=tab]");
await page.evaluate(() => window.scrollTo(0, 380));
await shot("answers", { wait: 1200 });

await browser.close();
