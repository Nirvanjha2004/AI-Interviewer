# Phase 1 Voice Loop: known gaps, why they happen, and proposed fixes

**Status:** Items 1, 2, 4, 5, 6, 7 and 10 fixed with TDD (Dec 2026) · items 3, 8 and 11 partly fixed · item 9 open · **Found in:** Phase 1 review, Dec 2026 · Related: [Phase 1 plan, section 6](../phases/phase-1-voice-loop/plan.md)

Ordered by priority. For fixed items, "What the user sees" and "Why it happens" describe the behaviour **before** the fix. The main case of each item was reproduced with a throwaway script driving `VoiceSession` / `VoiceActivityDetector` with mock providers and synthetic audio. The greeting part of item 1 comes from reading the code. Items 7-10 were found later with the real Deepgram service and synthetic speech. Nothing was tested with a real mic.

| # | Gap | What the script showed (before any fix) | Status |
|---|---|---|---|
| 1 | Barge-in is missed while the browser is still playing | 2.72s of audio sent in 4ms; interrupting right after produced no `audio.clear` | Fixed |
| 2 | Start of each utterance never reaches STT | Of the first 10 voiced chunks, STT received 1 | Fixed |
| 3 | Any loud sound counts as speech | White noise triggered `SPEECH_START` | Partly fixed: noise by item 4, missed speech by a new counting rule |
| 4 | "yeah" / "hmm" stops the AI | A "yeah" utterance during a reply triggered `audio.clear` | Fixed (live STT only) |
| 5 | TTFA leaves out the end-of-turn wait | TTFA reported 0.44ms, although 600ms of silence had to pass first | Fixed |
| 6 | Live STT disconnects after about 10s without speech | With a fake Deepgram that closes when idle, the next speech closed the user's call too | Fixed |
| 7 | The last words of an answer were cut (live STT) | Real Deepgram: "…in our payment service" became "Used Rudy's for" | Fixed |
| 8 | Technical words are misheard (live STT) | Real Deepgram: "Redis" became "Rides", "release" or "reduce" | Partly fixed (nova-3 + key terms) |
| 9 | The first sound of a live reply is slow | Real Deepgram TTS: about 0.9-1.2s to first audio | Open |
| 10 | Half an answer is lost if Deepgram stalls | 8 of 32 live runs, in two bad moments: results came about 5s late, and we waited only 2s | Fixed |
| 11 | Thinking for more than 0.6s ends the turn | From reading the code: "I used Redis for… (pause)" is sent as a full answer | Mostly fixed (word check) |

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

**What item 4 already fixed:** with live STT, noise over the AI only pauses it for up to a second, because noise produces no words.

**Missed speech (fixed):** the VAD needed 200ms of loud sound in a row, and every dip between syllables restarted the count. Whole answers or their first seconds were lost, even at normal volume. Now it counts loud chunks in the last 300ms: 160ms is enough when the AI is quiet, 200ms while it talks. The last second before that is also sent to STT (400ms while the AI talks, because it may be the AI's own voice).

36 synthetic clips (4 voices), while the AI is quiet:

| Volume | Never heard, before | Never heard, now | Start lost, now |
|---|---|---|---|
| 100% | 2 | 0 | 0 |
| 50% | 4 | 0 | 0 |
| 35% | 10 | 1 | 2 |

In the browser, "I would use a token bucket in Redis..." now arrives complete at 100% and 50% volume. At 35% it was still not heard.

**Costs:** fast, heavy typing now starts a turn more often (simulated: about 20 times a minute instead of 2). It produces no words, so no answer is sent, but some Deepgram audio is billed. Very loud echo (60% of the AI's voice, no echo cancellation) cut the AI off 4 times instead of 2; at 30% still none.

**Interrupting is still harder than answering:** while the AI talks the bar is higher, so 1 of 36 clips at normal volume and 6 at half volume never paused it.

**TDD:** `test_vad.py`, `test_speech_preroll.py`.

**Still open:** steady noise can keep a turn from ending, and very quiet speakers can be missed.

**Fix (revised after reading [Bolna](https://github.com/bolna-ai/bolna)'s source, commit `5c6dfbc`):** Bolna's main pipeline has no local voice model. It streams the mic to STT continuously and lets words decide. Two steps, neither needing a new dependency:

1. With live STT, send mic audio continuously instead of only after the VAD fires. **Cost:** silence is billed as audio too.
2. Make the loudness threshold adapt to the background noise of the room.

Silero VAD stays a later option if real calls still show problems. It would add `onnxruntime` and a model file.

**TDD plan:**

- **Red:** quiet audio reaches a live STT before the VAD fires, and the mock STT still gets none; speech over a steady fan still reaches `SPEECH_END`; a quiet speaker in a quiet room gives `SPEECH_START`.
- **Regression:** the existing `test_vad.py` must pass unchanged.

## 4. "yeah" / "hmm" stops the AI

**What the user sees:** a small nod of agreement cuts the AI off mid-sentence.

**Why it happens:** the interrupt decision is made from sound duration alone (200ms). No words are checked, so "yeah" and "wait, stop" look the same.

**Fix:** voice pauses the AI, words decide what happens next. Bolna also decides from words, but its AI keeps talking until they arrive. Pausing first hides that delay.

| Heard over the AI | Result |
|---|---|
| "yeah", "got it", "mm-hmm", one other word | Pause, then resume. Not saved as an answer |
| Noise, no words | Pause, then resume |
| A stop word ("wait", "actually", "no") | Stop |
| Two or more words that are not nods | Stop |
| Any word in the last second of the reply, or before the AI is audible | Stop: it is an answer, not a nod |

**TDD (done):** `backend/tests/test_word_barge_in.py`, `frontend/src/lib/__tests__/playerPause.test.ts`

- **Red:** the word table above; pause and resume; noise; words that arrive late or only in the final transcript; muting or typing while paused; the playback clock stands still while paused; the player loses no chunks.
- **Green:** `backend/app/voice/interruption.py` classifies the words. New `audio.pause` / `audio.resume` messages. `VoiceSession` resumes after `INTERRUPT_DECISION_MS` (1300ms) without words, and later words can still stop the AI.

**Why 1300ms:** [Deepgram's docs](https://developers.deepgram.com/docs/interim-results) say interim results arrive about once a second. With the real service they came 0.6-1.1s after the pause, so 1000ms sometimes ended just too early. Tune it with real calls.

**Known limits:**

- Mock STT invents words for any sound, so mock mode keeps the old rule (loudness only). The eval suite uses mock STT, so it does not cover this.
- The word lists are English only.
- If the AI's own voice leaks from the speakers into the mic, STT hears real words and can stop the AI.

## 5. TTFA leaves out the end-of-turn wait

**What the user sees:** the badge says 480ms, but the silence felt like more than a second.

**Why it happens:** `t0` is set in `mark_user_speech_ended` when the VAD **decides** the turn is over, which is 600ms after the last voiced chunk. The clock also stops when the server sends audio, so network and browser playback delay are not counted.

Example: 600ms wait + 480ms TTFA = about 1080ms of silence, plus network.

**Fix:** keep `ttfa_ms` as is, because the Phase 5 thresholds use it, and add `perceived_ms` measured from the last voiced chunk. Show that one in the UI. Shortening the 600ms wait is a separate change: it risks cutting people off while they think.

**TDD (done):** `backend/tests/test_perceived_latency.py`, `frontend/src/lib/__tests__/responseTime.test.ts`

- **Red:** 480ms TTFA after a 600ms wait reports 1080ms perceived; a spoken turn uses the configured wait; a typed turn adds none; the badge shows the wait and explains its parts.
- **Green:** `metrics.turn` has a new `perceived_ms`, and the UI badge shows "Wait 1080ms" with the breakdown on hover. `ttfa_ms` is unchanged, so the eval thresholds still mean the same thing.

**Known limit:** network and browser playback delay are still not counted.

## 6. Live STT disconnects after about 10s without speech

**What the user sees:** after a long AI reply or a long think, the call drops when they start to speak.

**Why it happens:** we send audio to Deepgram only while the candidate speaks. [Deepgram closes a connection](https://developers.deepgram.com/docs/audio-keep-alive) that gets no audio or `KeepAlive` message for about 10 seconds. `DeepgramStreamingSTT` sends no `KeepAlive`, and does not reconnect when a send fails. The error is not handled in `main.py` either, so the browser's WebSocket closes as well.

**Fix:** send `KeepAlive` every 3-5 seconds while idle, and reconnect if a send fails. This does not need continuous audio (item 3, step 1), so it adds no cost for silence.

**TDD (done):** `backend/tests/test_deepgram_connection.py`, against a local fake Deepgram server

- **Red:** a long silence keeps the same connection; no `KeepAlive` while audio flows; a drop mid-sentence or just before the turn ends loses no audio; confirmed words are not sent twice; an outage does not end the call, and the user is told once; retries are spaced out.
- **Green:** `DeepgramStreamingSTT` sends `KeepAlive` after 4 idle seconds. It keeps the audio of the current turn that has no final transcript yet (up to one minute) and sends it again after reconnecting. Connection errors no longer reach the call.
- **UI:** a new `stt.status` event shows "We can't hear you right now. Type your answer while we try to reconnect."
- **End to end:** the script that used to close the user's call now reconnects, and the call stays open.

**Known limits:**

- While Deepgram is unreachable, a connection attempt can hold up the call for up to 3 seconds. Attempts are at least 5 seconds apart, plus one at the end of a turn.
- A wrong API key also shows the banner. The backend log has the error type.
- There is no automated test for the banner itself.

## 7. The last words of an answer were cut (live STT)

**Why it happened:** at the end of a turn we sent `Finalize` and waited a fixed 80ms. Two things were wrong:

- The last words took longer than 80ms to arrive.
- Waiting longer was not enough. Deepgram is still processing the last word at that moment, and `Finalize` cuts through it. "Service" was lost in 5 of 24 live runs.

**TDD (done):** `backend/tests/test_deepgram_connection.py`

- **Red:** a slow final transcript; one that covers only part of the audio; one that never comes; a very late one that must not leak into the next answer; no `Finalize` while the last word is still being transcribed.
- **Green:** give Deepgram up to 500ms to notice the pause and finish by itself. Send `Finalize` only after that. Wait 2 seconds at most (6 since item 10), and then keep the words heard so far.
- **Live check:** the last word was there in 32 of 32 runs.

**Cost:** STT at the end of a turn now takes about 0.6-0.8s instead of 0.09s. The user has already waited 600ms of silence by then, so part of this could be saved by using Deepgram's own pause detection to end the turn.

## 8. Technical words are misheard (live STT)

**Why it matters:** the scorer grades the text, so "I used reduce for caching" can cost the candidate points.

One sentence with Redis, Kafka, Postgres and Kubernetes, spoken by three synthetic voices:

| Setup | "Redis" right | "Postgres" right |
|---|---|---|
| nova-2 (used at that time) | 0 of 3 | 2 of 3 |
| nova-2 + keywords | 1 of 3 | 2 of 3 |
| nova-3 | 0 of 3 | 2 of 3 |
| nova-3 + keyterms | 2 of 3 | 3 of 3 |

This is a small sample. Try it with real voices and accents before deciding.

**Fix (done):** nova-3, with the technical words from the job description and resume as key terms.

- `backend/app/voice/key_terms.py` has a fixed list of technical words. Only words from that list are sent, at most 50, job description first. Names, phone numbers and employers from the resume cannot be sent.
- A skill that is missing from the list gets no help. Add it to `TECH_TERMS`.
- Without a plan (no resume and job description) no key terms are sent.
- **TDD:** `backend/tests/test_key_terms.py`.

**Bigger live comparison:** 6 technical sentences in 4 synthetic voices, 48 technical words per setup:

| Setup | Technical words right | "Redis" right |
|---|---|---|
| nova-2 | 34 of 48 | 1 of 4 |
| nova-3 | 31 of 48 | 1 of 4 |
| **nova-3 + 21 key terms** | **41 of 48** | **4 of 4** |
| nova-3 + 50 key terms | 39 of 48 | 3 of 4 (once "Redux") |

- The gain comes from the key terms. nova-3 alone was not better than nova-2.
- Three ordinary sentences ("reduce", "release", "radius", "react") got no wrong technical words.
- Still wrong: "gRPC" (0 of 4) and "Nginx" (1 of 4). The synthetic voices may be saying these badly, so check with a real voice. "caching" is also often written as "cashing".

**Price check (27 Dec 2026, deepgram.com/pricing, pay as you go, streaming):**

| Setup | Per minute | 30 minutes of audio |
|---|---|---|
| nova-2 (used before; page gives $0.35/hour) | $0.0058 | $0.175 |
| nova-3, English | $0.0048 | $0.144 |
| nova-3, English + key terms ($0.0013 extra) | $0.0061 | $0.183 |
| nova-3, multilingual + key terms | $0.0071 | $0.213 |

- The nova-3 prices are promotional, with no end date given. At the old price ($0.0077), English + key terms would be $0.27 for 30 minutes.
- Key terms do not work with nova-2. The limit is 500 tokens in total; Deepgram advises 20-50 terms.
- Key terms show up in Deepgram's usage records, so send only skill names, never personal details from the resume.

## 9. The first sound of a live reply is slow

**What we measured:** about 0.9-1.2s from text to first audio, on top of 0.6-0.8s for the last words (item 7). That is about 1.5-2s before the LLM is counted. The target is 950ms at p95.

**Possible cause (not confirmed):** `DeepgramAuraStreamingTTS` opens a new HTTPS connection for every clause. Measure with one shared connection first. Twice a reply also took more than 15 seconds to generate; the cause is unknown.

## 10. Half an answer is lost if Deepgram stalls

**What we saw:** in 8 of 32 live runs the answer became "I used Redis for". The 8 were two groups of 4 parallel calls, all stuck together. Results stopped for about 5 seconds and then arrived complete. We stopped waiting after 2 seconds (`FINALIZE_WAIT_S`), so the rest was lost.

**The cause of the stall is not known.** All 4 parallel calls froze together, so it was something they share: our network, the route, or Deepgram. nova-3 is not ruled out either, because only nova-3 was running then. A second test (150 calls, nova-2 and nova-3 side by side) had no such stall. It had one moment when no connection could be opened, for both models.

**Fix (done):** the wait does not cure the stall; it saves the answer.

- Wait up to 6 seconds in total. The wait still ends as soon as the text is complete, so normal answers are not slower.
- After 2 seconds the server sends `stt.waiting`, and the room shows "Still listening…".
- If the line drops during the wait, that is noticed at once. We reconnect and send the audio again.

**TDD:** `test_deepgram_connection.py` (a 4.8s stall, a drop during the wait, a wait that must not double), `test_still_listening.py` and `stillListening.test.tsx`.

**Live check:** 32 of 32 answers complete. No stall longer than 2 seconds happened in that run, so the 6 second wait itself is proven only with the fake server.

**Limits:** a stall longer than 6 seconds still loses words. Typed answers and other messages from the browser wait too while this wait is running.

## 11. Thinking for more than 0.6s ends the turn

**What the user sees:** they say "I used Redis for", think for a second, and the AI already starts to answer. "Caching" becomes a separate answer, and the scorer grades the two halves separately.

**Why it happens:** the turn ends after 600ms of silence, whatever the words were. Deepgram's `is_final` does not help. It means "this text will not change", not "the user is done".

**Fix (done):** look at the last word (`backend/app/voice/turn_end.py`).

- If the text stops on a word like "for", "and", "because" or "the", hold it until there have been 2 seconds of silence (`UNFINISHED_WAIT_MS`).
- If the user carries on, both parts become one answer. If not, we send what we have.
- Other sentences are answered as fast as before.
- Noise, muting or typing during the wait does not lose the first part.

**TDD:** `backend/tests/test_unfinished_answers.py`.

**Live check:** 3 sentences, 2 synthetic voices, volume raised, pauses in the middle:

| Pause | Joined into one answer |
|---|---|
| 0.4s | 6 of 6 |
| 1.0s | 5 of 6 |
| 1.5s | 5 of 6 |
| 2.5s | 0 of 6, as expected |

Both misses had one cause: "I moved the" was heard as "I moved that." with a full stop.

**Limits:** it cannot catch "I used Redis" followed by a pause, because that already looks complete. The word list is English only. Other options we did not take: a longer wait for everyone (slower replies), or a model made for detecting the end of a turn, such as Deepgram Flux (biggest change, not tested).

## What is left

1. **One real call with a mic**, to see if echo and room noise are real problems (rest of item 3).
2. **Item 9**.
3. **Item 10**: one later live run had a result about 6 seconds late, so 6 seconds is not always enough.
4. **Item 8**: check "gRPC" and "Nginx" with a real voice.

## Full run in a real browser (27 Dec 2026)

Chrome, the real frontend and backend, live Deepgram. The mic was fed synthetic speech, and the LLM was mock.

**Worked:** the whole interview from resume to scorecard (11 answers), captions, a nod, an interruption (paused after 0.4s, stopped after 1.3s), 15 seconds of silence, mute, ending the call. No browser errors. The AI's voice started 1.5-1.9s after the user stopped.

**Problems found:**

| Problem | Evidence |
|---|---|
| **The start of an answer can be lost at normal volume (item 3). Fixed after this run** | "I would use a token bucket in Redis for each client, return..." became "Client return..." and "In Redis, for each client, return...". Speech was detected 1.5s after it began, and only about 0.3s is kept |
| Quiet speech is worse | The 9 clips at 35% volume: 5 never detected in an offline check |
| Loud echo makes the AI interrupt itself | With 60% of the AI's voice fed back: cut off 2 times. With 10% and 30%: none. Chrome's echo cancellation was not part of this test |
| "for" heard as "fur." | The unfinished-sentence check missed it, so one answer became two |

## Before calling this verified

**Done with real Deepgram STT and TTS** (synthetic speech, fake LLM, no browser): a normal answer, a nod over the AI, "wait" over the AI, 18 seconds of silence, and a line dropped mid-sentence. A very short "yeah" (0.24s clip) did not pause the AI at all.

**Still to do:** run at least one real call with a mic and live STT, LLM and TTS providers, once with headphones and once with laptop speakers to check for echo.
