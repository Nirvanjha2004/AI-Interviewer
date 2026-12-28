import type { ConnState } from "../lib/wsClient";
import { FormEvent, KeyboardEvent, PointerEvent, useEffect, useRef, useState } from "react";
import { InterviewStageKey } from "../lib/interviewApi";
import { CallbackMark } from "./CallbackMark";

export type AiState = "idle" | "listening" | "thinking" | "speaking";

export interface RoomTurn {
  id: string;
  role: "user" | "ai";
  text: string;
}

interface RoomStageProps {
  connState: ConnState;
  roleTitle: string | null;
  stage: InterviewStageKey;
  topic: string | null;
  questionIndex: number;
  totalQuestions: number;
  aiState: AiState;
  /** The answer is over, but its transcript is late. */
  stillListening: boolean;
  micLevel: number;
  muted: boolean;
  aiCaption: string;
  turns: RoomTurn[];
  partialCaption: string;
  startedAt: number | null;
  hasPlan: boolean;
  micError: string | null;
  devText: string;
  onDevText: (value: string) => void;
  onSend: (e: FormEvent) => void;
  onStart: () => void;
  onEnd: () => void;
  onToggleMute: () => void;
  onDone: () => void;
}

export const INTERVIEWER_PHOTO = "/room/interviewer.jpg";
export const YOU_PHOTO = "/room/you.jpg";

const STATE_LABEL: Record<AiState, string> = {
  idle: "waiting…",
  listening: "listening…",
  thinking: "thinking…",
  speaking: "speaking…",
};

export const SPLIT_MIN = 36;
export const SPLIT_MAX = 88;

export function clampSplit(value: number): number {
  return Math.min(SPLIT_MAX, Math.max(SPLIT_MIN, value));
}

export function formatElapsed(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const mm = String(Math.floor(s / 60)).padStart(2, "0");
  const ss = String(s % 60).padStart(2, "0");
  return `${mm}:${ss}`;
}

function useNow(active: boolean) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [active]);
  return now;
}

function MicBars({ level, active }: { level: number; active: boolean }) {
  return (
    <span className={`mic-bars ${active ? "on" : ""}`} aria-hidden="true">
      {[0.55, 1, 0.75, 0.9, 0.5].map((k, i) => (
        <i key={i} style={{ height: `${4 + (active ? Math.min(1, level) * 18 * k : 0)}px` }} />
      ))}
    </span>
  );
}

const Icon = {
  mic: (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
      <rect x="9" y="3" width="6" height="12" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
    </svg>
  ),
  micOff: (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
      <path d="M3 3l18 18M9 9v2a3 3 0 0 0 5 2M15 9.3V6a3 3 0 0 0-5.9-.8M5 11a7 7 0 0 0 11 5.7M12 18v3" />
    </svg>
  ),
  captions: (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
      <rect x="3" y="5" width="18" height="14" rx="3" /><path d="M10 10.5a2 2 0 1 0 0 3M16 10.5a2 2 0 1 0 0 3" />
    </svg>
  ),
  end: (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor">
      <path d="M12 9c-2.6 0-5.1.6-7.3 1.8-.6.3-.9 1-.8 1.6l.4 2.3c.1.7.8 1.2 1.5 1l2.6-.7c.6-.2 1-.7 1-1.3v-1.6c1.7-.4 3.4-.4 5.2 0v1.6c0 .6.4 1.1 1 1.3l2.6.7c.7.2 1.4-.3 1.5-1l.4-2.3c.1-.6-.2-1.3-.8-1.6C17.1 9.6 14.6 9 12 9z" />
    </svg>
  ),
  play: <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor"><path d="M7 4.5v15l12-7.5z" /></svg>,
  send: (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M5 12h14M13 6l6 6-6 6" />
    </svg>
  ),
};

export function RoomStage(props: RoomStageProps) {
  const { connState, aiState, stage, questionIndex, totalQuestions } = props;
  const connected = connState === "connected";
  const connecting = connState === "connecting";
  const now = useNow(true);
  const [captionsOn, setCaptionsOn] = useState(true);
  // Optional photos: drop files into frontend/public/room/. Missing files fall back to the orb.
  const [interviewerPhoto, setInterviewerPhoto] = useState(true);
  const [youPhoto, setYouPhoto] = useState(true);
  const feedRef = useRef<HTMLDivElement>(null);
  const compareRef = useRef<HTMLDivElement>(null);
  const [split, setSplit] = useState(50);
  const [dragging, setDragging] = useState(false);

  const splitFromPointer = (clientX: number) => {
    const box = compareRef.current?.getBoundingClientRect();
    if (!box || box.width === 0) return;
    setSplit(clampSplit(((clientX - box.left) / box.width) * 100));
  };
  const onHandleDown = (e: PointerEvent<HTMLButtonElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    setDragging(true);
    splitFromPointer(e.clientX);
  };
  const onHandleMove = (e: PointerEvent<HTMLButtonElement>) => {
    if (dragging) splitFromPointer(e.clientX);
  };
  const onHandleKey = (e: KeyboardEvent<HTMLButtonElement>) => {
    const step = e.shiftKey ? 10 : 4;
    if (e.key === "ArrowLeft") setSplit((v) => clampSplit(v - step));
    else if (e.key === "ArrowRight") setSplit((v) => clampSplit(v + step));
    else if (e.key === "Home") setSplit(SPLIT_MIN);
    else if (e.key === "End") setSplit(SPLIT_MAX);
    else return;
    e.preventDefault();
  };
  const showQuestion = connected && totalQuestions > 0 && (stage === "core_questions" || stage === "follow_up");
  const clock = new Date(now).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" });

  useEffect(() => {
    const el = feedRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [props.turns, props.partialCaption]);

  // Words are on screen but not yet sent: the candidate can skip the thinking pause.
  const canFinish = connected && Boolean(props.partialCaption);
  const { onDone } = props;
  useEffect(() => {
    if (!canFinish) return;
    const onKey = (e: globalThis.KeyboardEvent) => {
      const onControl = e.target instanceof Element && e.target.closest("input, textarea, select, button, a");
      if (e.key !== "Enter" || e.repeat || onControl) return;
      e.preventDefault();
      onDone();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [canFinish, onDone]);

  const feedStatus = !connected
    ? connecting
      ? "Connecting…"
      : "Waiting to start"
    : props.stillListening
    ? "Still listening…"
    : props.partialCaption
    ? "Listening to you"
    : aiState === "speaking"
    ? "Interviewer speaking"
    : aiState === "listening"
    ? "Listening to you"
    : aiState === "thinking"
    ? "Thinking"
    : "Waiting for your answer";

  return (
    <div className="window" aria-label="Live interview room">
      <div className="window-bar">
        <span className="window-brand">
          <CallbackMark size={22} mood={connected && aiState === "speaking" ? "talking" : "idle"} />
          Callback
        </span>
        <span className="window-menu">Session</span>
        <span className="window-menu">View</span>
        <span className="window-menu">Help</span>
        <span className="window-clock">{clock}</span>
      </div>

      <div className="window-body">
        <div
          className={`compare ${dragging ? "dragging" : ""}`}
          ref={compareRef}
          style={{ ["--split" as string]: `${split}%` }}
        >
          <span className="view-tag their" aria-hidden="true">Their view</span>
          <span className="view-tag yours" aria-hidden="true">Your view</span>

        {/* Left: the call */}
        <section className="call" aria-label="Call">
          <header className="call-head">
            <span className="lights" aria-hidden="true"><i /><i /><i /></span>
            <span className="call-title">
              {props.roleTitle ?? "Freeform practice"}
              {connected && <span className="live-chip">LIVE</span>}
            </span>
            <span className="call-head-right">
              {showQuestion && (
                <span className="q-chip">Q {Math.min(questionIndex + 1, totalQuestions)}/{totalQuestions}</span>
              )}
            </span>
          </header>

          <div
            className={`call-video ${interviewerPhoto ? "has-photo" : ""}`}
            data-state={connected ? aiState : "idle"}
          >
            {interviewerPhoto && (
              <img
                className="call-photo"
                src={INTERVIEWER_PHOTO}
                alt=""
                onError={() => setInterviewerPhoto(false)}
              />
            )}
            {interviewerPhoto ? (
              <span className="ai-pill">
                <span className="mini-orb" />
                AI interviewer · {connected ? (props.stillListening ? "one moment…" : STATE_LABEL[aiState]) : "ready"}
              </span>
            ) : (
              <div className="orb-wrap" data-state={connected ? aiState : "idle"}>
                <span className="orb-ring" />
                <span className="orb-ring r2" />
                <div className="orb" />
              </div>
            )}
            <div className={`self-tile ${youPhoto ? "has-photo" : ""}`}>
              {youPhoto && (
                <img className="self-photo" src={YOU_PHOTO} alt="" onError={() => setYouPhoto(false)} />
              )}
              <MicBars level={props.micLevel} active={connected && !props.muted} />
              <span>You{props.muted ? " · muted" : ""}</span>
            </div>
            {captionsOn && (
              <div className="caption" aria-live="polite">
                <b>Interviewer</b>
                <p>
                  {props.aiCaption ||
                    (connected
                      ? "Starting in a moment…"
                      : "Press start, allow the microphone and answer out loud. You can interrupt any time.")}
                </p>
              </div>
            )}
          </div>

          <div className="call-controls">
            {connected ? (
              <>
                <button className={`round ${props.muted ? "off" : ""}`} onClick={props.onToggleMute} aria-label={props.muted ? "Unmute microphone" : "Mute microphone"} aria-pressed={props.muted}>
                  {props.muted ? Icon.micOff : Icon.mic}
                </button>
                <button className={`round ${captionsOn ? "" : "off"}`} onClick={() => setCaptionsOn((v) => !v)} aria-label="Toggle captions" aria-pressed={captionsOn}>
                  {Icon.captions}
                </button>
                <button className="round hang" onClick={props.onEnd} aria-label="End call">
                  {Icon.end}
                </button>
              </>
            ) : (
              <button className="start-call" onClick={props.onStart} disabled={connecting}>
                {Icon.play}
                {connecting ? "Connecting…" : props.hasPlan ? "Start interview" : "Start freeform call"}
              </button>
            )}
          </div>
        </section>

        {/* Right: what only you see, revealed right of the divider */}
        <div className="your-view">
          <div className="your-view-dim" aria-hidden="true" />
        <section className="notes" aria-label="Live transcript">
          <header className="notes-head">
            <span className="status-line" role="status">
              <span className={`status-dot ${connected ? "on" : ""}`} />
              {feedStatus}
            </span>
            <span className="topic-select">{props.topic ?? "Introduction"}</span>
          </header>

          <div className="notes-feed" ref={feedRef}>
            {props.turns.length === 0 && !props.partialCaption && (
              <p className="notes-empty">
                {props.hasPlan
                  ? "Your questions are ready and grounded in your resume. The transcript streams here."
                  : "Tip: add a resume and job description above for tailored questions."}
              </p>
            )}
            {props.turns.map((t, i) => {
              const isLast = i === props.turns.length - 1;
              return t.role === "ai" ? (
                <div key={t.id} className="line ai">
                  <span className="who">
                    <span className="tag">INTERVIEWER</span>
                    {isLast && connected && <em>{STATE_LABEL[aiState]}</em>}
                  </span>
                  <p>
                    {t.text}
                    {isLast && aiState === "speaking" && <span className="cursor" />}
                  </p>
                </div>
              ) : (
                <div key={t.id} className="line you">
                  <p>{t.text}</p>
                </div>
              );
            })}
            {props.partialCaption && (
              <div className="line you partial">
                <p>
                  {props.partialCaption}
                  <span className="cursor" />
                </p>
              </div>
            )}
          </div>

          {canFinish && (
            <div className="done-row">
              <button type="button" className="done-btn" onClick={onDone}>
                I'm done <kbd>Enter</kbd>
              </button>
            </div>
          )}

          <form className="notes-input" onSubmit={props.onSend}>
            <input
              type="text"
              aria-label="Type an answer instead of speaking"
              placeholder={connected ? "No mic? Type your answer…" : "Start the call to answer"}
              value={props.devText}
              onChange={(e) => props.onDevText(e.target.value)}
              disabled={!connected}
            />
            <button type="submit" className="send" disabled={!connected || !props.devText.trim()} aria-label="Send answer">
              {Icon.send}
            </button>
          </form>

          <footer className="notes-foot">
            <span className="rec">
              <span className={`rec-dot ${connected ? "on" : ""}`} />
              REC {connected && props.startedAt !== null ? formatElapsed((now - props.startedAt) / 1000) : "00:00"}
            </span>
            {connected ? (
              <button className="foot-btn" onClick={props.onEnd}>End</button>
            ) : (
              <button className="foot-btn" onClick={props.onStart} disabled={connecting}>Start</button>
            )}
          </footer>
          {props.micError && <p className="notes-error">{props.micError}</p>}
        </section>
        </div>

        <div className="divider" aria-hidden="true" />
        <button
          type="button"
          className="divider-handle"
          role="slider"
          aria-label="Compare their view and your view"
          aria-valuemin={SPLIT_MIN}
          aria-valuemax={SPLIT_MAX}
          aria-valuenow={Math.round(split)}
          aria-valuetext={`${Math.round(split)}% their view`}
          onPointerDown={onHandleDown}
          onPointerMove={onHandleMove}
          onPointerUp={() => setDragging(false)}
          onPointerCancel={() => setDragging(false)}
          onKeyDown={onHandleKey}
        >
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M9 6l-6 6 6 6M15 6l6 6-6 6" />
          </svg>
        </button>
        {!dragging && split === 50 && <span className="drag-hint" aria-hidden="true">Drag to compare</span>}
        </div>
      </div>
    </div>
  );
}
