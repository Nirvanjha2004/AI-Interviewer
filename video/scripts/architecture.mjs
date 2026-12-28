// Builds docs/architecture.excalidraw and docs/architecture.png from the layout below.
// It runs Excalidraw's own library in headless Chrome, so the file opens and edits in excalidraw.com.
//   node scripts/architecture.mjs
// After editing the .excalidraw by hand, export the PNG from Excalidraw instead of re-running this.
import { writeFileSync } from "node:fs";
import { resolve } from "node:path";
import puppeteer from "puppeteer-core";

const CHROME = process.env.CHROME ?? "C:/Program Files/Google/Chrome/Application/chrome.exe";
const DOCS = resolve("../docs");

const col = {
  you: ["#e8590c", "#ffd8a8"], voice: ["#1971c2", "#a5d8ff"], brain: ["#6741d9", "#d0bfff"],
  gate: ["#e67700", "#ffec99"], mem: ["#2f9e44", "#b2f2bb"], store: ["#495057", "#e9ecef"], ci: ["#0c8599", "#99e9f2"],
};
const els = [];
const box = (x, y, w, h, kind, text, extra = {}) =>
  els.push({
    type: "rectangle", x, y, width: w, height: h, strokeColor: col[kind][0], backgroundColor: col[kind][1],
    fillStyle: "solid", roughness: 1, strokeWidth: 2, roundness: { type: 3 },
    label: { text, fontSize: 18, fontFamily: 1, strokeColor: "#1e1e1e" }, ...extra,
  });
const frame = (x, y, w, h, kind, title) => {
  els.push({ type: "rectangle", x, y, width: w, height: h, strokeColor: col[kind][0], backgroundColor: "transparent", strokeStyle: "dashed", roughness: 1, strokeWidth: 2, roundness: { type: 3 } });
  els.push({ type: "text", x: x + 18, y: y + 12, text: title, fontSize: 22, fontFamily: 1, strokeColor: col[kind][0] });
};
const text = (x, y, t, size = 20, color = "#1e1e1e") => els.push({ type: "text", x, y, text: t, fontSize: size, fontFamily: 1, strokeColor: color });
const arrow = (pts, label, extra = {}) => {
  const [x, y] = pts[0];
  els.push({
    type: "arrow", x, y, points: pts.map(([px, py]) => [px - x, py - y]), strokeColor: "#343a40", strokeWidth: 2, roughness: 1,
    endArrowhead: "arrow", ...(label && { label: { text: label, fontSize: 16, fontFamily: 1 } }), ...extra,
  });
};
const lane = (y, n, title, sub) => {
  els.push({ type: "line", x: 0, y, points: [[0, 0], [2370, 0]], strokeColor: "#ced4da", strokeStyle: "dashed", strokeWidth: 1 });
  text(0, y + 22, `${n}  ${title}`, 30, "#1e1e1e");
  text(0, y + 62, sub, 18, "#868e96");
};

// Title
text(0, 0, "Callback: how a mock interview runs", 44);
text(0, 62, "Every box below exists in the code. Real providers are optional: with mock ones the whole app runs offline with no API keys.", 20, "#868e96");

// 1. Before the call
lane(120, "1", "Before the call", "Resume + job post become a prep sheet. No LLM is used here.");
box(0, 230, 300, 110, "you", "Prepare page\nresume file (PDF, TXT, MD)\n+ the job post");
box(500, 230, 340, 110, "brain", "Prep sheet builder\nskills, resume highlights,\ncore questions + what a\nstrong answer covers");
box(1040, 230, 320, 110, "you", "Prep sheet\ndrag questions into the\norder they're asked in");
box(1560, 230, 260, 110, "store", "plans.db\nkept 7 days, so a\nrefresh keeps it");
arrow([[300, 285], [500, 285]], "POST /api/sessions");
arrow([[840, 285], [1040, 285]]);
arrow([[1360, 285], [1560, 285]], "PATCH order");

// 2. The live call
lane(390, "2", "The live call", "One WebSocket per call. The AI talks and listens at the same time.");
box(0, 520, 300, 200, "you", "Interview room\n(browser)\nmic + speaker,\nlive captions,\ntyped answers if no mic");

frame(470, 480, 520, 430, "voice", "Voice loop  (ears + mouth)");
box(500, 530, 460, 110, "voice", "Turn detection (VAD)\n0.6 s of silence ends a turn; waits\nlonger after an unfinished word");
box(500, 660, 460, 100, "voice", "Streaming speech-to-text\nDeepgram nova-3 + key terms (or mock)");
box(500, 780, 460, 100, "voice", "Streaming text-to-speech\nDeepgram or OpenAI (or mock)");
arrow([[300, 580], [500, 585]], "mic audio");
arrow([[500, 830], [300, 680]], "voice");
text(470, 925, "Barge-in: your voice pauses the AI, real words stop it.\n\"Yeah\" and background noise don't.", 18, "#e03131");

frame(1110, 480, 600, 430, "brain", "Interview brain");
box(1140, 530, 540, 110, "brain", "State machine (plain rules, < 1 ms)\nIntro -> Core question <-> Follow-up (max 2) -> Wrap-up\nfollow-up only if the answer is short, vague or a trick");
box(1140, 660, 260, 130, "brain", "Interviewer agent\nwrites the next line\nfrom the prep sheet\nand your notebook");
box(1420, 660, 260, 130, "brain", "Silent scorer\ngrades every answer\nin the background\n(keyword heuristic)");
box(1140, 806, 260, 92, "brain", "Handles \"repeat that?\",\nearly goodbyes and\nprompt injection");
arrow([[960, 710], [1140, 600]], "final transcript");
arrow([[1140, 760], [960, 830]], "sentences, streamed");

frame(1810, 480, 560, 430, "gate", "LLM gateway");
box(1840, 530, 500, 140, "gate", "One door for every LLM call\nfirst-word timeout 2.5 s, then 1 retry\ncircuit breaker: 3 failures -> skip for 60 s\ncost ledger: tokens, time, $ per call");
box(1840, 700, 230, 120, "gate", "Primary LLM\nany OpenAI-compatible\nmodel (e.g. Gemini)");
box(2100, 700, 240, 130, "gate", "Fallback LLM\nGroq or mock; last\nresort: the prep\nsheet's question", { strokeStyle: "dashed" });
arrow([[1680, 585], [1840, 600]], "prompt / reply", { startArrowhead: "arrow" });
arrow([[1955, 670], [1955, 700]]);
arrow([[2220, 670], [2220, 700]], "", { strokeStyle: "dashed" });
text(1840, 848, "on timeout, error or empty reply", 16, "#e67700");

// 3. After the call
lane(1010, "3", "After the call", "Signed-in users keep their history, and the AI remembers what to drill next time.");
box(1420, 1120, 260, 110, "brain", "Scorecard + debrief\nverdict, per-answer\nscores, coach notes");
box(1420, 1260, 260, 80, "store", "history.db\nevery finished interview");
box(1780, 1120, 300, 130, "mem", "Memory reconciler\nADD / UPDATE / RETIRE\n/ IGNORE; a weak area is\nretired only with proof");
box(2130, 1120, 240, 130, "mem", "memory.db\ncoaching notebook\n(drag to Mastered\non the dashboard)");
arrow([[1550, 790], [1550, 1120]]);
text(1565, 1050, "all grades", 16, "#343a40");
arrow([[1550, 1230], [1550, 1260]]);
arrow([[1680, 1175], [1780, 1185]]);
arrow([[2080, 1185], [2130, 1185]]);
arrow([[2250, 1120], [2250, 955], [1270, 955], [1270, 910]], "", { strokeStyle: "dashed", strokeColor: "#2f9e44" });
text(1620, 965, "next interview: the top 3 notes go into the interviewer's prompt", 16, "#2f9e44");
box(0, 1120, 300, 130, "store", "Accounts\nClerk (Google) or\nemail + password\nauth.db");

// 4. Quality gate
lane(1390, "4", "Quality gate in CI", "Runs on every push. Free, because it uses mock providers.");
box(0, 1500, 380, 120, "ci", "33 simulated candidates\nstrong, vague, rambling,\nbarge-in, noisy, prompt-injection");
box(500, 1500, 420, 120, "ci", "The real backend\nWebSocket, brain, gateway, memory\non mock providers");
box(1040, 1500, 380, 120, "ci", "Rule-based judges\n13 pass/fail limits in\nevals/thresholds.yaml");
box(1540, 1500, 380, 120, "ci", "GitHub Actions\na regression fails the build\n(+ backend, frontend, Docker)");
arrow([[380, 1560], [500, 1560]]);
arrow([[920, 1560], [1040, 1560]]);
arrow([[1420, 1560], [1540, 1560]]);
text(0, 1645, "Not covered yet: a run with live providers (tier 2 is set up but has not been run), and judging answer quality with an LLM.", 18, "#e03131");

// ---- render in Excalidraw itself ----
const browser = await puppeteer.launch({ executablePath: CHROME, headless: true });
const page = await browser.newPage();
await page.setContent(`<!doctype html><html><head><script>window.EXCALIDRAW_ASSET_PATH="https://esm.sh/@excalidraw/excalidraw@0.18.0/dist/prod/";</script>
<script type="module">import * as EX from "https://esm.sh/@excalidraw/excalidraw@0.18.0?bundle-deps"; window.EX = EX; window.ready = true;</script></head><body></body></html>`);
await page.waitForFunction("window.ready === true", { timeout: 120000 });
const out = await page.evaluate(async (skeleton) => {
  const { convertToExcalidrawElements, exportToBlob, serializeAsJSON } = window.EX;
  await document.fonts.load("20px Virgil").catch(() => {});
  const elements = convertToExcalidrawElements(skeleton, { regenerateIds: true });
  const appState = { exportBackground: true, viewBackgroundColor: "#ffffff", exportScale: 2, exportWithDarkMode: false };
  const blob = await exportToBlob({ elements, appState, files: {}, exportPadding: 40, mimeType: "image/png" });
  const buf = new Uint8Array(await blob.arrayBuffer());
  let bin = ""; for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode(...buf.subarray(i, i + 0x8000));
  return { json: serializeAsJSON(elements, { viewBackgroundColor: "#ffffff" }, {}, "local"), png: btoa(bin) };
}, els);
writeFileSync(`${DOCS}/architecture.excalidraw`, out.json);
writeFileSync(`${DOCS}/architecture.png`, Buffer.from(out.png, "base64"));
console.log("wrote", els.length, "shapes");
await browser.close();
