# Phase 1 Voice Loop: known gaps, why they happen, and proposed fixes

**Status:** Items 1, 2 and 5 fixed with TDD (Dec 2026) · items 3 and 4 open · **Found in:** Phase 1 review, Dec 2026 · Related: [Phase 1 plan, section 6](../phases/phase-1-voice-loop/plan.md)

Ordered by priority. For fixed items, "What the user sees" and "Why it happens" describe the behaviour **before** the fix. The main case of each item was reproduced with a throwaway script driving `VoiceSession` / `VoiceActivityDetector` with mock providers and synthetic audio. The greeting part of item 1 comes from reading the code. Nothing here was tested with a real mic or cloud STT/TTS.

| # | Gap | What the script showed (before any fix) | Status |
|---|---|---|---|
| 1 | Barge-in is missed while the browser is still playing | 2.72s of audio sent in 4ms; interrupting right after produced no `audio.clear` | Fixed |
| 2 | Start of each utterance never reaches STT | Of the first 10 voiced chunks, STT received 1 | Fixed |
| 3 | Any loud sound counts as speech | White noise triggered `SPEECH_START` | Open |
| 4 | "yeah" / "hmm" stops the AI | A "yeah" utterance during a reply triggered `audio.clear` | Open |
| 5 | TTFA leaves out the end-of-turn wait | TTFA reported 0.44ms, although 600ms of silence had to pass first | Fixed |

## How we fix these: test-driven development

For each item, in this order:

1. **Red:** write a test that describes the correct behaviour and watch it fail. If it passes already, the bug is not what we think it is.
2. **Green:** write the smallest change that makes it pass.
3. **Refactor:** clean up while the tests stay green.
4. **Regression:** run the full backend tests, frontend tests and eval suite, then commit that item.

Rules for voice tests: use a fake clock instead of real sleeps where possible, synthetic PCM instead of a mic, and a TTS that returns audio instantly. The last one matters because the default mock is paced near real time and hides bugs like item 1.

## 1. Barge-in is missed while the browser is still playing

**What the user sees:** they interrupt, but the AI keeps talking. Its next reply is queued behind the old audio.

**Why it happens:** the server confuses "finished sending" with "finished playing".

- `_run_ai_response` (`backend/app/voice/session.py`) sets `is_ai_speaking = False` as soon as the last chunk is **sent**.
- A TTS that generates faster than real time leaves seconds of audio queued in the browser.
- The VAD emits `BARGE_IN` only when `is_ai_speaking` is true, and only `BARGE_IN` leads to `audio.clear`. The browser does not stop playback on `vad.status`.
- Tests can miss this because the mock TTS is paced at 15ms per 20ms chunk, close to real time.

`handle_text_input` checks the same flag, so typed input has the same problem.

**The opening greeting cannot be interrupted either:** `send_opening_greeting` never sets `is_ai_speaking`, and `main.py` awaits it before starting the receive loop, so mic audio is not processed until the whole greeting is sent.

**Side effect on history:** a reply that was fully sent is saved in full, even if the user heard only part of it.

**Fix:**
- Track playback separately from generation: add up the duration of sent audio to estimate when playback ends, and correct it with the `client.playback_mark` messages that already exist.
- Treat the AI as speaking until playback ends, and send `audio.clear` for the turn that is **playing**.
- If the reply was already saved, trim that history entry to the clauses actually played.
- Run the greeting as a cancellable task, like any other reply.

**TDD (done):** `backend/tests/test_playback_barge_in.py`

- **Red:** 10 tests: interrupt after everything is sent but still playing; no `audio.clear` once playback has ended; playback marks correct the estimate; bogus marks are harmless; a saved reply is trimmed or removed; typed input clears old audio; the greeting can be interrupted, also over the real websocket.
- **Green:** new `ReplyPlayback` (`backend/app/voice/playback.py`) tracks sent and played audio. `is_ai_speaking` is now computed as "generating or still playing". The greeting runs as turn 0 in a background task.
- **Also changed:** the eval bot now ignores an `audio.clear` that belongs to an earlier turn, because typed input during playback now sends one.

**Known limit:** without playback marks the server only estimates playback, so network delay can make it slightly early.

## 2. Start of each utterance never reaches STT

**What the user sees:** the first word can be cut or misheard. Short answers like "Yes" suffer most.

**Why it happens:** the VAD needs 200ms (10 chunks) of continuous voice before it confirms speech, and `handle_audio_chunk` feeds STT only after that. The first 9 chunks (180ms) are thrown away. Quiet word beginnings below the loudness threshold are lost too.

**Fix:** keep a rolling pre-roll buffer of the last 300ms or so and send it to STT on `SPEECH_START`, before the live audio.

**TDD (done):** `backend/tests/test_speech_preroll.py`

- **Red:** every chunk from the first word reaches STT in order and once; the buffer stays bounded after long silence; it is not replayed in the next turn; muting drops it; only one caption is sent for the whole pre-roll.
- **Green:** `VoiceSession._preroll` keeps the undecided chunks plus 100ms before them (280ms with defaults) and sends them when speech is confirmed.

## 3. Any loud sound counts as speech

**What the user sees:** a fan, traffic or keyboard noise can interrupt the AI. Constant noise can also stop the turn from ever ending. A quiet speaker may not be detected.

**Why it happens:** the plan specified Silero VAD, but `vad.py` only compares loudness (RMS) with a fixed threshold of 0.02. Loudness says how strong a sound is, not whether it is a voice. The threshold also does not adapt to the mic or room. Browser noise suppression helps, but is not a guarantee.

**Fix:** put Silero VAD behind the current `process_chunk` interface and keep RMS as the offline fallback. Silero uses a different frame size (512 samples at 16kHz, to be confirmed for the chosen version), so the 320-sample chunks need re-buffering.

**TDD plan:**

- **Red:** add short recorded clips (speech, fan, keyboard) as fixtures. Speech gives `SPEECH_START`; fan and keyboard give nothing; speech over a fan still reaches `SPEECH_END`; 320-sample input is re-buffered without losing samples; a missing model falls back to RMS.
- **Green:** move the "is this voice?" decision behind a small detector interface with RMS and Silero versions. Leave the timing logic in `VoiceActivityDetector` unchanged.
- **Regression:** the existing `test_vad.py` must pass unchanged with the RMS version. Synthetic tones are not voices, so Silero needs the recorded clips.

**Decision needed first:** this adds `onnxruntime` and a model file to the install and the Docker image.

## 4. "yeah" / "hmm" stops the AI

**What the user sees:** a small nod of agreement cuts the AI off mid-sentence.

**Why it happens:** the interrupt decision is made from sound duration alone (200ms). No words are checked, so "yeah" and "wait, stop" look the same.

**Fix:** use two steps. On voice, pause or lower the AI audio. Then check the partial transcript: resume for a backchannel ("yeah", "okay", "hmm"), cancel for a stop phrase ("wait", "actually") or 2-3 other words. If no transcript arrives in a short window, cancel.

**Trade-off:** waiting for words adds delay, which is why the audio should pause first. This needs a new pause/resume message in the protocol, and depends on item 1.

**TDD plan:**

- **Red, pure logic:** a classifier table: "yeah", "okay", "uh-huh" are backchannels; "wait", "stop", "actually" cancel; three other words cancel; empty text is undecided.
- **Red, session:** voice during a reply sends `audio.pause`; "yeah" then sends `audio.resume` and starts no new turn; "wait" sends `audio.clear`; no transcript within the window (fake clock) sends `audio.clear`.
- **Red, frontend:** the player pauses, resumes without losing chunks, and clears while paused.
- **Green:** the classifier, then the protocol messages, then session and player. The playback clock in `ReplyPlayback` must stop while paused.
- **Watch:** "yeah" can also be a real answer when the AI has just asked a yes/no question. Only treat it as a backchannel while audio is still playing.

## 5. TTFA leaves out the end-of-turn wait

**What the user sees:** the badge says 480ms, but the silence felt like more than a second.

**Why it happens:** `t0` is set in `mark_user_speech_ended` when the VAD **decides** the turn is over, which is 600ms after the last voiced chunk. The clock also stops when the server sends audio, so network and browser playback delay are not counted.

Example: 600ms wait + 480ms TTFA = about 1080ms of silence, plus network.

**Fix:** keep `ttfa_ms` as is, because the Phase 5 thresholds use it, and add `perceived_ms` measured from the last voiced chunk. Show that one in the UI. Shortening the 600ms wait is a separate change: it risks cutting people off while they think.

**TDD (done):** `backend/tests/test_perceived_latency.py`, `frontend/src/lib/__tests__/responseTime.test.ts`

- **Red:** 480ms TTFA after a 600ms wait reports 1080ms perceived; a spoken turn uses the configured wait; a typed turn adds none; the badge shows the wait and explains its parts.
- **Green:** `metrics.turn` has a new `perceived_ms`, and the UI badge shows "Wait 1080ms" with the breakdown on hover. `ttfa_ms` is unchanged, so the eval thresholds still mean the same thing.

**Known limit:** network and browser playback delay are still not counted.

## What is left

1. **Item 3**, once the extra dependency is agreed.
2. **Item 4**, which builds on item 1 and works better after item 3.

## Before calling this verified

Defaults are mock: scripted captions, scripted replies and a tone instead of a voice. Run at least one real call with a mic and live STT, LLM and TTS providers, once with headphones and once with laptop speakers to check for echo.
