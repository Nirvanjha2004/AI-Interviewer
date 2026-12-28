import { loadFont as loadBricolage } from "@remotion/google-fonts/BricolageGrotesque";
import { loadFont as loadInter } from "@remotion/google-fonts/Inter";
import { loadFont as loadMono } from "@remotion/google-fonts/JetBrainsMono";
import type { CSSProperties, FC, ReactNode } from "react";
import {
  AbsoluteFill, Easing, Img, interpolate, Sequence, spring, staticFile, useCurrentFrame, useVideoConfig,
} from "remotion";

// The app's own design tokens (frontend/src/index.css).
const C = {
  paper: "#F4F2ED", paper2: "#EBE8E1", ink: "#17171B", ink2: "#55555E", line: "#DDD9D0",
  signal: "#C43E1A", signalBright: "#F06A3F", good: "#1F7A5C", goodBright: "#5CC4A0",
  room: "#121215", room2: "#1C1C21", roomLine: "#2C2C33",
};
const display = loadBricolage("normal", { weights: ["600", "700"], subsets: ["latin"] }).fontFamily;
const body = loadInter("normal", { weights: ["400", "500", "600"], subsets: ["latin"] }).fontFamily;
const mono = loadMono("normal", { weights: ["400", "500"], subsets: ["latin"] }).fontFamily;

const ease = Easing.bezier(0.22, 1, 0.36, 1);
const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

/** 0 → 1 between two frames, eased. */
const t = (frame: number, from: number, to: number) => interpolate(frame, [from, to], [0, 1], { ...clamp, easing: ease });

/** Fades a whole scene in and out. */
function Scene({ dur, bg, children }: { dur: number; bg: string; children: ReactNode }) {
  const f = useCurrentFrame();
  const o = interpolate(f, [0, 10, dur - 10, dur], [0, 1, 1, 0], clamp);
  return <AbsoluteFill style={{ background: bg, opacity: o }}>{children}</AbsoluteFill>;
}

/** Text that rises in. */
function Rise({ at, children, style, y = 28 }: { at: number; children: ReactNode; style?: CSSProperties; y?: number }) {
  const f = useCurrentFrame();
  const p = t(f, at, at + 22);
  return <div style={{ opacity: p, transform: `translateY(${(1 - p) * y}px)`, ...style }}>{children}</div>;
}

function Mark({ size = 96, dark = false }: { size?: number; dark?: boolean }) {
  return (
    // Same mark as frontend/public/favicon.svg.
    <svg width={size} height={size} viewBox="0 0 26 26">
      <rect width="26" height="26" rx="7" fill={dark ? C.paper : C.ink} />
      <path d="M17.5 9.2A5.6 5.6 0 1 0 18 16" fill="none" stroke={dark ? C.ink : C.paper} strokeWidth="2.2" strokeLinecap="round" />
      <circle cx="18.6" cy="16.6" r="2" fill={C.signalBright} />
    </svg>
  );
}

function Kicker({ n, label, dark }: { n: string; label: string; dark?: boolean }) {
  return (
    <div style={{ fontFamily: mono, fontSize: 22, letterSpacing: 4, color: dark ? C.signalBright : C.signal, textTransform: "uppercase" }}>
      {n} · {label}
    </div>
  );
}

/** A browser window holding a real screenshot (2880 × 1800). */
function Window({
  src, at, width, path, dark, cropTop = 0, cropLeft = 0, zoom = 1, pan = 0, style,
}: {
  src: string; at: number; width: number; path: string; dark?: boolean;
  /** Screenshot pixels hidden above / to the left; zoom enlarges the screenshot inside the window. */
  cropTop?: number; cropLeft?: number; zoom?: number; pan?: number; style?: CSSProperties;
}) {
  const f = useCurrentFrame();
  const p = spring({ frame: f - at, fps: 30, config: { damping: 200, mass: 0.9 } });
  const scale = (width * zoom) / 2880;
  const viewH = 1800 * (width / 2880) * 0.86;
  const drift = interpolate(f, [at, at + 260], [0, pan], clamp);
  return (
    <div
      style={{
        width, borderRadius: 18, overflow: "hidden", background: dark ? C.room2 : "#fff",
        border: `1px solid ${dark ? C.roomLine : C.line}`,
        boxShadow: dark ? "0 40px 120px rgba(0,0,0,.55)" : "0 40px 100px rgba(23,23,27,.16), 0 4px 14px rgba(23,23,27,.06)",
        opacity: p, transform: `translateY(${(1 - p) * 80}px) scale(${0.96 + 0.04 * p})`, ...style,
      }}
    >
      <div style={{ height: 46, display: "flex", alignItems: "center", gap: 9, padding: "0 18px", borderBottom: `1px solid ${dark ? C.roomLine : C.line}`, background: dark ? C.room : C.paper2 }}>
        {[0, 1, 2].map((i) => <div key={i} style={{ width: 13, height: 13, borderRadius: 7, background: dark ? "#3A3A42" : "#CFCAC0" }} />)}
        <div style={{ marginLeft: 18, fontFamily: mono, fontSize: 17, color: dark ? "#8B8B95" : C.ink2 }}>{path}</div>
      </div>
      <div style={{ height: viewH, overflow: "hidden" }}>
        <Img
          src={staticFile(`shots/${src}.png`)}
          style={{ width: width * zoom, maxWidth: "none", display: "block", marginTop: -(cropTop + drift) * scale, marginLeft: -cropLeft * scale }}
        />
      </div>
    </div>
  );
}

/** A small note pinned to a screenshot. */
function Callout({ at, children, style, dark }: { at: number; children: ReactNode; style: CSSProperties; dark?: boolean }) {
  const f = useCurrentFrame();
  const p = spring({ frame: f - at, fps: 30, config: { damping: 14, stiffness: 160 } });
  return (
    <div
      style={{
        position: "absolute", display: "flex", alignItems: "center", gap: 12, padding: "16px 22px", borderRadius: 14,
        background: dark ? C.paper : C.ink, color: dark ? C.ink : C.paper, fontFamily: body, fontWeight: 600, fontSize: 25,
        boxShadow: "0 18px 50px rgba(0,0,0,.28)", opacity: Math.min(1, p * 1.4), transform: `scale(${0.8 + 0.2 * p})`, ...style,
      }}
    >
      <div style={{ width: 10, height: 10, borderRadius: 5, background: C.signalBright, flex: "none" }} />
      {children}
    </div>
  );
}

const h1: CSSProperties = { fontFamily: display, fontWeight: 700, letterSpacing: -3, lineHeight: 0.98, margin: 0 };

// 1 ── Logo and promise
function Intro() {
  const f = useCurrentFrame();
  const pop = spring({ frame: f - 4, fps: 30, config: { damping: 12, stiffness: 120 } });
  const slide = t(f, 22, 46);
  return (
    <Scene dur={120} bg={C.paper}>
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 28, transform: `translateY(${-110 * slide}px)` }}>
          <div style={{ transform: `scale(${pop}) rotate(${(1 - pop) * -40}deg)` }}><Mark size={120} /></div>
          <div style={{ ...h1, fontSize: 120, letterSpacing: -4, color: C.ink, opacity: slide, transform: `translateX(${(1 - slide) * -30}px)` }}>Callback</div>
        </div>
        <div style={{ position: "absolute", top: 560, textAlign: "center" }}>
          <Rise at={48}><div style={{ ...h1, fontSize: 76, color: C.ink }}>Rehearse out loud.</div></Rise>
          <Rise at={62}><div style={{ ...h1, fontSize: 76, color: C.signal }}>Get the callback.</div></Rise>
        </div>
      </AbsoluteFill>
    </Scene>
  );
}

// 2 ── The problem
function Problem() {
  const f = useCurrentFrame();
  const strike = t(f, 58, 80);
  return (
    <Scene dur={135} bg={C.ink}>
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
        <Rise at={6}><div style={{ ...h1, fontSize: 104, color: C.paper }}>Interviews are spoken.</div></Rise>
        <Rise at={30}>
          <div style={{ ...h1, fontSize: 104, color: "#6E6E78", position: "relative", display: "inline-block", marginTop: 14 }}>
            Practice usually isn't.
            <div style={{ position: "absolute", left: 0, top: "54%", height: 8, width: `${strike * 100}%`, background: C.signalBright, borderRadius: 4 }} />
          </div>
        </Rise>
        <Rise at={84}>
          <div style={{ fontFamily: body, fontSize: 34, color: "#B9B9C2", marginTop: 54, maxWidth: 1180, lineHeight: 1.4 }}>
            Callback is an AI interviewer that reads your resume, asks out loud, and lets you interrupt it.
          </div>
        </Rise>
      </AbsoluteFill>
    </Scene>
  );
}

/** Left column of a product scene. */
function Copy({ n, label, title, lines, dark }: { n: string; label: string; title: ReactNode; lines: string[]; dark?: boolean }) {
  return (
    <div style={{ width: 560, flex: "none" }}>
      <Rise at={4}><Kicker n={n} label={label} dark={dark} /></Rise>
      <Rise at={12}><div style={{ ...h1, fontSize: 82, color: dark ? C.paper : C.ink, marginTop: 26 }}>{title}</div></Rise>
      <div style={{ marginTop: 40, display: "grid", gap: 20 }}>
        {lines.map((l, i) => (
          <Rise key={l} at={34 + i * 12} y={16}>
            <div style={{ display: "flex", gap: 16, fontFamily: body, fontSize: 28, lineHeight: 1.35, color: dark ? "#B9B9C2" : C.ink2 }}>
              <span style={{ fontFamily: mono, fontSize: 22, color: dark ? C.goodBright : C.good, paddingTop: 4 }}>✓</span>
              {l}
            </div>
          </Rise>
        ))}
      </div>
    </div>
  );
}

const Row = ({ children }: { children: ReactNode }) => (
  <AbsoluteFill style={{ flexDirection: "row", alignItems: "center", gap: 90, padding: "0 110px" }}>{children}</AbsoluteFill>
);

// 3 ── Prepare
function Prepare() {
  return (
    <Scene dur={210} bg={C.paper}>
      <Row>
        <Copy n="01" label="Prepare" title={<>Grounded in<br />your story.</>}
          lines={["Drop in a resume and paste the job post", "Questions come from your own projects", "Drag them into the order you want"]} />
        <div style={{ position: "relative" }}>
          <Window src="prepare" path="/prepare" at={14} width={1060} zoom={1.2} cropLeft={240} cropTop={70} pan={230} />
          <Callout at={70} style={{ right: -36, top: 150 }}>4 questions from your resume</Callout>
          <Callout at={100} style={{ left: -40, bottom: 120 }}>Drag to reorder</Callout>
        </div>
      </Row>
    </Scene>
  );
}

/** Mic → ears → brain → voice, with a pulse travelling along it. */
function Pipeline({ at }: { at: number }) {
  const f = useCurrentFrame();
  const steps = ["Your voice", "Speech-to-text", "Interview brain", "LLM gateway", "AI voice"];
  const pulse = ((f - at) % 60) / 60;
  return (
    <div style={{ position: "absolute", left: 0, right: 0, bottom: 64, display: "flex", justifyContent: "center", alignItems: "center" }}>
      {steps.map((s, i) => {
        const p = t(f, at + i * 6, at + i * 6 + 18);
        const lit = Math.abs(pulse * (steps.length - 1) - i) < 0.6 && f > at + 40;
        return (
          <div key={s} style={{ display: "flex", alignItems: "center", opacity: p }}>
            <div style={{ padding: "12px 20px", borderRadius: 10, whiteSpace: "nowrap", fontFamily: mono, fontSize: 20, color: lit ? C.ink : "#C9C9D1", background: lit ? C.signalBright : C.room2, border: `1px solid ${lit ? C.signalBright : C.roomLine}` }}>{s}</div>
            {i < steps.length - 1 && <div style={{ width: 40, height: 2, background: C.roomLine }} />}
          </div>
        );
      })}
    </div>
  );
}

// 4 ── Perform
function Perform() {
  return (
    <Scene dur={270} bg={C.room}>
      <Row>
        <Copy dark n="02" label="Perform" title={<>A real voice<br />call.</>}
          lines={["Answer out loud, or type", "Interrupt it any time", "Live captions and a live coach"]} />
        <div style={{ position: "relative" }}>
          <Window dark src="room" path="/interview" at={16} width={1060} zoom={1.12} cropLeft={20} cropTop={0} pan={110} />
          <Callout dark at={90} style={{ left: -44, top: 470 }}>Talk over it: it stops and listens</Callout>
          <Callout dark at={130} style={{ right: -30, bottom: 90 }}>Every answer graded in the background</Callout>
        </div>
      </Row>
      <Pipeline at={70} />
    </Scene>
  );
}

// 5 ── Review
function Review() {
  const f = useCurrentFrame();
  const swap = t(f, 110, 130);
  return (
    <Scene dur={225} bg={C.paper}>
      <Row>
        <Copy n="03" label="Review" title={<>Know exactly<br />what landed.</>}
          lines={["A score, a verdict and the reasons", "Every answer on depth, clarity, role fit", "The weak spot, with a coach's note"]} />
        <div style={{ position: "relative", width: 1060, height: 830 }}>
          <div style={{ position: "absolute", inset: 0, opacity: 1 - swap }}>
            <Window src="debrief" path="/interview · debrief" at={14} width={1060} zoom={1.2} cropLeft={240} cropTop={200} pan={60} />
          </div>
          <div style={{ position: "absolute", inset: 0, opacity: swap, transform: `translateY(${(1 - swap) * 30}px)` }}>
            <Window src="answers" path="/interviews/…" at={0} width={1060} zoom={1.2} cropLeft={240} cropTop={440} pan={100} />
          </div>
          <Callout at={60} style={{ right: -30, top: 60, opacity: 1 - swap }}>Strong Hire · 4.5 / 5</Callout>
          <Callout at={140} style={{ left: -40, bottom: 140 }}>Answer by answer</Callout>
        </div>
      </Row>
    </Scene>
  );
}

// 6 ── Remember
function Remember() {
  return (
    <Scene dur={195} bg={C.paper}>
      <Row>
        <Copy n="04" label="Remember" title={<>It remembers<br />your weak spots.</>}
          lines={["A coaching notebook after every call", "Weak topics come first next time", "Drag a note to Mastered when you've nailed it"]} />
        <div style={{ position: "relative" }}>
          <Window src="notebook" path="/dashboard" at={14} width={1060} zoom={1.2} cropLeft={240} cropTop={140} pan={160} />
          <Callout at={80} style={{ right: -30, top: 200 }}>Seen twice: drilled first</Callout>
        </div>
      </Row>
    </Scene>
  );
}

// 7 ── Under the hood (every line is in the code today)
function Engine() {
  const cards = [
    ["Streaming speech-to-text", "Deepgram nova-3, primed with tech terms from your resume."],
    ["Barge-in", "Your voice pauses the AI. Real words stop it. \"Yeah\" doesn't."],
    ["LLM gateway", "First-word timeout, retry, backup model, circuit breaker, cost per call."],
    ["Coaching memory", "Notes are added, updated or retired only after real proof."],
    ["Eval gate in CI", "33 simulated candidates: vague, rambling, noisy, prompt-injection."],
    ["Open source", "FastAPI · WebSockets · React · SQLite. Runs offline with mock providers."],
  ];
  return (
    <Scene dur={225} bg={C.room}>
      <AbsoluteFill style={{ padding: "110px 130px" }}>
        <Rise at={4}><Kicker dark n="05" label="Under the hood" /></Rise>
        <Rise at={12}><div style={{ ...h1, fontSize: 82, color: C.paper, marginTop: 22 }}>Built for a real conversation.</div></Rise>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 26, marginTop: 64 }}>
          {cards.map(([title, line], i) => (
            <Rise key={title} at={36 + i * 9} y={24}>
              <div style={{ background: C.room2, border: `1px solid ${C.roomLine}`, borderRadius: 18, padding: "32px 30px", minHeight: 210 }}>
                <div style={{ fontFamily: mono, fontSize: 18, color: C.signalBright }}>{String(i + 1).padStart(2, "0")}</div>
                <div style={{ fontFamily: display, fontWeight: 600, fontSize: 36, color: C.paper, marginTop: 14, letterSpacing: -1 }}>{title}</div>
                <div style={{ fontFamily: body, fontSize: 24, lineHeight: 1.4, color: "#A9A9B3", marginTop: 12 }}>{line}</div>
              </div>
            </Rise>
          ))}
        </div>
      </AbsoluteFill>
    </Scene>
  );
}

// 8 ── End card
function Outro() {
  const f = useCurrentFrame();
  const pop = spring({ frame: f - 4, fps: 30, config: { damping: 12 } });
  return (
    <Scene dur={150} bg={C.paper}>
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", textAlign: "center" }}>
        <div style={{ transform: `scale(${pop})` }}><Mark size={132} /></div>
        <Rise at={16}><div style={{ ...h1, fontSize: 96, color: C.ink, marginTop: 40 }}>Rehearse out loud.</div></Rise>
        <Rise at={28}><div style={{ ...h1, fontSize: 96, color: C.signal }}>Get the callback.</div></Rise>
        <Rise at={50}>
          <div style={{ marginTop: 56, display: "inline-flex", alignItems: "center", gap: 14, padding: "18px 30px", borderRadius: 14, background: C.ink, color: C.paper, fontFamily: mono, fontSize: 28 }}>
            github.com/Nirvanjha2004/AI-Interviewer
          </div>
        </Rise>
      </AbsoluteFill>
    </Scene>
  );
}

const SCENES: [FC, number][] = [
  [Intro, 120], [Problem, 135], [Prepare, 210], [Perform, 270], [Review, 225], [Remember, 195], [Engine, 225], [Outro, 150],
];
export const LAUNCH_FRAMES = SCENES.reduce((s, [, d]) => s + d, 0);

export function Launch() {
  const { fps } = useVideoConfig();
  let from = 0;
  return (
    <AbsoluteFill style={{ background: C.paper }}>
      {SCENES.map(([S, d], i) => {
        const el = (
          <Sequence key={i} from={from} durationInFrames={d} premountFor={fps}>
            <S />
          </Sequence>
        );
        from += d;
        return el;
      })}
    </AbsoluteFill>
  );
}
