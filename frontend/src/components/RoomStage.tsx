import { FormEvent, useEffect, useRef, useState } from "react";
import { ArrowRight, Captions, CaptionsOff, Mic, MicOff, PhoneOff, Play, RotateCcw } from "lucide-react";
import { formatElapsed } from "../lib/format";
import { useNow } from "../lib/hooks";
import { InterviewStageKey } from "../lib/interviewApi";
import { loadPrefs } from "../lib/prefs";
import type { ConnState } from "../lib/wsClient";
import { LogoMark } from "./ui/Logo";

export { formatElapsed };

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
  /** Shown after the call: a link down to the debrief. */
  hasDebrief?: boolean;
}

const STATE_LABEL: Record<AiState, string> = {
  idle: "waiting…",
  listening: "listening to you…",
  thinking: "thinking…",
  speaking: "speaking…",
};

function MicBars({ level, active }: { level: number; active: boolean }) {
  return (
    <span className="mic-bars" aria-hidden="true">
      {[0.55, 1, 0.75, 0.9, 0.5].map((k, i) => (
        <i key={i} className={active ? "on" : ""} style={{ height: `${4 + (active ? Math.min(1, level) * 18 * k : 0)}px` }} />
      ))}
    </span>
  );
}

export function RoomStage(props: RoomStageProps) {
  const { connState, aiState, stage, questionIndex, totalQuestions, turns, partialCaption, onDone } = props;
  const connected = connState === "connected";
  const connecting = connState === "connecting";
  const live = connected || connecting;
  const ended = !live && turns.length > 0;
  const now = useNow(connected);
  const [captionsOn, setCaptionsOn] = useState(() => loadPrefs().captions);
  const feedRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = feedRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [turns, partialCaption]);

  // Words are on screen but not yet sent: the candidate can skip the thinking pause.
  const canFinish = connected && Boolean(partialCaption);
  useEffect(() => {
    if (!canFinish) return;
    const onKey = (e: KeyboardEvent) => {
      const onControl = e.target instanceof Element && e.target.closest("input, textarea, select, button, a");
      if (e.key !== "Enter" || e.repeat || onControl) return;
      e.preventDefault();
      onDone();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [canFinish, onDone]);

  const feedStatus = !connected
    ? connecting ? "Connecting…" : ended ? "Call ended" : "Waiting to start"
    : props.stillListening ? "Still listening…"
    : partialCaption ? "Listening to you"
    : aiState === "speaking" ? "Interviewer speaking"
    : aiState === "listening" ? "Listening to you"
    : aiState === "thinking" ? "Thinking"
    : "Waiting for your answer";

  const showQuestion = connected && totalQuestions > 0 && (stage === "core_questions" || stage === "follow_up");
  const youLine = props.muted
    ? "You are muted. Type in the transcript, or unmute to talk."
    : partialCaption || (aiState === "speaking" ? "Waiting for the interviewer to finish." : "Listening… take a moment, then press Enter or I'm done.");

  return (
    <div className="room-grid-main">
      <section aria-label="Call" className="call">
        {!live && !ended && (
          <div className="call-center rise">
            <div style={{ maxWidth: 440 }}>
              <div className="call-mic"><Mic size={34} strokeWidth={1.8} aria-hidden="true" /></div>
              <h2 className="call-h">Ready when you are.</h2>
              <p className="call-p">
                {props.hasPlan
                  ? "The interviewer opens with a short intro, then asks your core questions. Interrupt any time."
                  : "General questions, no prep sheet. Allow the microphone when asked and answer out loud."}
              </p>
              <button type="button" className="btn b-sig btn-lg" style={{ minWidth: 220 }} onClick={props.onStart}>
                <Play size={14} fill="currentColor" aria-hidden="true" />
                {props.hasPlan ? "Start interview" : "Start freeform call"}
              </button>
              <p className="call-hint">No mic? You can type every answer in the transcript.</p>
            </div>
          </div>
        )}

        {connecting && (
          <div className="call-center" role="presentation">
            <div>
              <div className="call-mic"><span className="spinner-lg spin" aria-hidden="true" /></div>
              <h2 className="call-h">Connecting…</h2>
              <p className="call-p">Opening the line and your microphone.</p>
            </div>
          </div>
        )}

        {connected && (
          <>
            <div className="call-live">
              <div className="speaker">
                <div className="orb lg">
                  {aiState === "speaking" && <><span className="ring" /><span className="ring r2" /></>}
                  <div className="orb-core"><LogoMark size={28} tone="bare" /></div>
                </div>
                <div>
                  <div style={{ fontWeight: 600 }}>Interviewer</div>
                  <div className="mono" style={{ fontSize: 13, color: "var(--on-room-2)", marginTop: 4 }}>
                    {props.stillListening ? "one moment…" : STATE_LABEL[aiState]}
                  </div>
                </div>
                <div style={{ flex: 1 }} />
                <span className="mono" style={{ fontSize: 12, color: "var(--on-room-2)", textAlign: "right" }}>
                  {(props.topic ?? "Introduction").toUpperCase()}
                  {showQuestion && <><br />Q {Math.min(questionIndex + 1, totalQuestions)}/{totalQuestions}</>}
                </span>
              </div>
              {captionsOn ? (
                <p className="call-caption" aria-live="polite">{props.aiCaption || "Starting in a moment…"}</p>
              ) : (
                <p className="call-p" style={{ margin: 0, textAlign: "left" }}>Captions are off. Listening only.</p>
              )}
              <div className="you-strip">
                <span className="avatar light">You</span>
                <div style={{ flex: 1, minWidth: 0, fontSize: 14, lineHeight: 1.45, color: partialCaption ? "var(--on-room)" : "var(--on-room-2)" }}>{youLine}</div>
                <MicBars level={props.micLevel} active={!props.muted} />
              </div>
            </div>
            <div className="call-controls">
              <button type="button" className="ctl" onClick={props.onToggleMute} aria-pressed={props.muted} aria-label={props.muted ? "Unmute microphone" : "Mute microphone"}>
                {props.muted ? <MicOff size={18} aria-hidden="true" /> : <Mic size={18} aria-hidden="true" />}{props.muted ? "Unmute" : "Mute"}
              </button>
              <button type="button" className="ctl" onClick={() => setCaptionsOn((v) => !v)} aria-pressed={captionsOn} aria-label="Toggle captions">
                {captionsOn ? <Captions size={18} aria-hidden="true" /> : <CaptionsOff size={18} aria-hidden="true" />}CC
              </button>
              {canFinish && (
                <button type="button" className="ctl pop-in" onClick={onDone}>
                  I'm done <kbd>Enter</kbd>
                </button>
              )}
              <button type="button" className="ctl end" onClick={props.onEnd} aria-label="End call">
                <PhoneOff size={18} aria-hidden="true" />End
              </button>
            </div>
          </>
        )}

        {ended && (
          <div className="call-center rise">
            <div style={{ maxWidth: 440 }}>
              <h2 className="call-h">Call ended.</h2>
              <p className="call-p">
                {turns.filter((t) => t.role === "user").length} answers in this call.
                {props.hasDebrief ? " Your debrief is below." : " Finish more of the interview next time to get a full score."}
              </p>
              <div style={{ display: "flex", gap: 10, justifyContent: "center", flexWrap: "wrap" }}>
                {props.hasDebrief && <a className="btn b-sig" href="#debrief">See your debrief<ArrowRight size={16} aria-hidden="true" /></a>}
                <button type="button" className="btn b-room" onClick={props.onStart}><RotateCcw size={15} aria-hidden="true" />Start a new call</button>
              </div>
            </div>
          </div>
        )}
      </section>

      <aside aria-label="Live transcript" className="transcript">
        <div className="transcript-head">
          <span className="status-line" role="status">
            <span className="dot" style={{ background: connected ? "var(--signal-bright)" : "var(--room-line-2)" }} />
            {feedStatus}
          </span>
          <span className="mono" style={{ fontSize: 12, color: "var(--on-room-2)" }}>
            REC {connected && props.startedAt !== null ? formatElapsed((now - props.startedAt) / 1000) : "00:00"}
          </span>
        </div>
        <div className="transcript-feed scroll room-scroll" ref={feedRef}>
          {turns.length === 0 && !partialCaption && (
            <p className="transcript-empty">
              {props.hasPlan ? "Your questions are ready and grounded in your resume. The conversation shows up here." : "The conversation shows up here as you talk."}
            </p>
          )}
          {turns.map((t, i) => (
            <div key={t.id} className={`line ${t.role} rise-fast`}>
              <div className="mono line-who">
                {t.role === "ai" ? "INTERVIEWER" : "YOU"}
                {t.role === "ai" && i === turns.length - 1 && connected && <em> · {STATE_LABEL[aiState]}</em>}
              </div>
              {t.text}
              {t.role === "ai" && i === turns.length - 1 && aiState === "speaking" && <span className="cursor" />}
            </div>
          ))}
          {partialCaption && (
            <div className="line user partial">
              <div className="mono line-who">YOU · speaking</div>
              {partialCaption}<span className="cursor" />
            </div>
          )}
        </div>
        <form className="transcript-input" onSubmit={props.onSend}>
          <input
            type="text"
            className="field on-room"
            aria-label="Type an answer instead of speaking"
            placeholder={connected ? "No mic? Type your answer…" : "Start the call to answer"}
            value={props.devText}
            onChange={(e) => props.onDevText(e.target.value)}
            disabled={!connected}
            autoComplete="off"
          />
          <button type="submit" className="icon-btn send-btn" disabled={!connected || !props.devText.trim()} aria-label="Send answer">
            <ArrowRight size={16} strokeWidth={2.2} aria-hidden="true" />
          </button>
        </form>
        {props.micError && <p className="transcript-error" role="alert">{props.micError}</p>}
      </aside>
    </div>
  );
}
