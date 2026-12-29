# Callback: the complete project overview

Everything about this project in one place: what it is, how it works, what was measured before and after each change, what is proven, what is not, and what to do next.

Written 29 December 2026. All numbers below come from the project's own notes, test runs and eval reports. Where a number comes from a small sample, synthetic voices or mock providers, it says so.

---

## Contents

1. [The project in one paragraph](#1-the-project-in-one-paragraph)
2. [Timeline](#2-timeline)
3. [Architecture](#3-architecture)
4. [Phase 1: the voice loop](#4-phase-1-the-voice-loop)
5. [Phase 2: the interview brain](#5-phase-2-the-interview-brain)
6. [Phase 3: the LLM gateway](#6-phase-3-the-llm-gateway)
7. [Phase 4: long-term memory and accounts](#7-phase-4-long-term-memory-and-accounts)
8. [Phase 5: the eval harness](#8-phase-5-the-eval-harness)
9. [Moving to a real LLM (Gemini)](#9-moving-to-a-real-llm-gemini)
10. [The first spoken tests](#10-the-first-spoken-tests)
11. [Frontend: pages, login, redesign, bundle size](#11-frontend-pages-login-redesign-bundle-size)
12. [All before/after metrics in one table](#12-all-beforeafter-metrics-in-one-table)
13. [Tests and quality gates](#13-tests-and-quality-gates)
14. [Costs](#14-costs)
15. [What is proven and what is not](#15-what-is-proven-and-what-is-not)
16. [Known gaps, by priority](#16-known-gaps-by-priority)
17. [What to do next](#17-what-to-do-next)
18. [How to talk about this project](#18-how-to-talk-about-this-project)
19. [Glossary](#19-glossary)
20. [Where to find things](#20-where-to-find-things)

---

## 1. The project in one paragraph

**Callback** is a voice mock interviewer. You upload a resume and paste a job description, and the app builds a "prep sheet" of interview questions from them. Then you talk to an AI interviewer out loud, in the browser, like a real phone screen. It asks follow-ups when an answer is thin, lets you interrupt it, and gives a scorecard at the end. It also keeps a **coaching notebook**: it remembers your weak topics across interviews and asks about them first next time. Every change is checked by an **eval harness** of 33 simulated candidates that runs in CI.

**Stack**

- **Backend:** Python, FastAPI and WebSockets, with SQLite for storage.
- **Frontend:** React 19, Vite 6 and React Router 7.
- **Speech:** Deepgram for speech-to-text and text-to-speech.
- **LLM:** Gemini (`gemini-3.5-flash-lite`) through an OpenAI-compatible gateway.
- **Login:** Clerk (Google) or email + password.
- **Deployment:** Docker.

**Size (29 Dec 2026)**

| Part | Lines |
|---|---|
| Backend app code | 5,836 |
| Backend tests | 5,364 |
| Eval harness | 1,283 |
| Frontend (TS/TSX/CSS) | 6,804 |
| Commits | 51 |
| Pull requests | 7, all merged |

---

## 2. Timeline

| Date (Dec 2026) | What happened | Commits |
|---|---|---|
| 16 | Architecture docs, 5-phase plan, Phase 1 voice loop, Phase 2 brain, Phase 3 gateway | `55a1f15`, `a8720b9`, `36a0fce` |
| 24 | Phase 4 memory, Phase 5 eval harness, first redesign, accounts, history, Docker | `73f4509` → `555915f` |
| 25–27 | Voice hardening with real Deepgram: barge-in, first word, last word, keep-alive, key terms, stalls, thinking pauses | `c6abe43` → `17ac4fd` |
| 27 | Brain, gateway, memory and eval fixes. PRs #1–#5 merged | `7aa786a` → `ca518f4` |
| 27–28 | Tuned for a real LLM (Gemini). First spoken tests. Goodbye handling, 4 s thinking time, "I'm done" button | `6d620e2` → `f3a9437` |
| 28 | Multi-page app, Clerk login, full redesign, smaller bundle, launch video, README. PRs #6 and #7 merged | `f34a5b9` → `f4433f6` |

Every phase was built test-first (TDD): write a failing test that shows the bug, make it pass, then run every test again.

---

## 3. Architecture

Diagram: [`docs/architecture.png`](architecture.png) (source: `architecture.excalidraw`).

```
BEFORE THE CALL
  Resume + job description ──► parser ──► briefing (prep sheet, no LLM) ──► plans.db
                                                     ▲
                                 coaching notes ─────┘ (top 3 from memory.db)

THE LIVE CALL (one WebSocket per call)
  Mic (20 ms chunks) ─► VAD ─► Deepgram STT ─► turn-end logic ─► state machine
                                                                    │
                                    ┌───────────────────────────────┤
                                    ▼                               ▼
                         Interviewer (LLM via gateway)      Scorer (background,
                                    │                         never delays voice)
                                    ▼
                         sentence chunker ─► Deepgram TTS ─► browser speaker
                         (barge-in: user speech pauses/stops playback)

AFTER THE CALL
  Scorecard ─► history.db
           └─► memory extractor ─► reconciler (ADD / UPDATE / RETIRE / IGNORE) ─► memory.db
                                                                              └─► audit log

QUALITY GATE IN CI
  33 personas ─► real backend on mock providers ─► rule judges ─► 13 gates ─► PASS / FAIL
```

**The five SQLite databases**

| Database | Contents |
|---|---|
| `auth` | Users and their links to Clerk |
| `plans` | Prep sheets, kept for 7 days |
| `history` | Past interviews and scorecards |
| `memory` | The coaching notebook and its audit log |
| `cost_ledger` | Tokens, time and cost of each LLM call |

**Why it is built this way**

- **One WebSocket for the whole call.** The browser never talks to Deepgram or the LLM directly. Keys stay on the server.
- **The state machine is plain Python, not AI.** It decides in under 1 ms what comes next (intro → core question ⇄ follow-up → wrap-up). This makes it predictable and testable.
- **The scorer runs in the background**, so grading never adds delay to the voice.
- **Each provider sits behind an interface:** `StreamingSTT`, the LLM provider and `Embedder`. Every one has a mock, so tests and CI cost nothing.

---

## 4. Phase 1: the voice loop

**Goal:** mic → VAD → STT → LLM → TTS → speaker, fast, and interruptible like a real person.

### Before/after

| # | Problem | Before | After | Commit |
|---|---|---|---|---|
| 1 | Interrupting the AI while the browser was still playing | 2.72 s of audio sent in 4 ms; an interruption right after did nothing. The greeting could not be interrupted at all | Interruption works until playback really ends, greeting included | `c6abe43` |
| 2 | First word of each answer lost | Of the first 10 voiced chunks, STT received **1** | All chunks reach STT (a 280 ms pre-roll buffer) | `48b425e` |
| 3 | Reported wait was too low | Badge said **0.44 ms** TTFA, hiding the 600 ms end-of-turn wait | A new `perceived_ms` includes the wait (e.g. 480 + 600 = **1080 ms** shown) | `48b425e` |
| 4 | "yeah" or a noise stopped the AI | Any 200 ms of sound stopped it | Sound **pauses** the AI and words decide. "yeah", "got it" or noise resumes; "wait" or a real sentence stops it | `b8f1a2f` |
| 5 | Deepgram closed after ~10 s of silence and **dropped the whole call** | Reproduced with a fake server | KeepAlive after 4 idle seconds and reconnect with audio replay. Live test: 18 s of silence and a dropped line both survived | `1174329` |
| 6 | Last word of an answer cut ("…payment service" → "…payment") | Lost in **5 of 24** live runs | **32 of 32** live runs complete | `9f3720e` |
| 7 | Technical words misheard ("Redis" → "Rides", "release") | **34 of 48** technical words right, Redis **1 of 4** | **41 of 48**, Redis **4 of 4** (nova-3 + 21 key terms) | `513693c` |
| 8 | Deepgram stalls for ~5 s and half the answer was lost | **8 of 32** live runs lost half the answer | Wait up to 6 s (ends early when complete) and show "Still listening…". **32 of 32** complete | `e82b080` |
| 9 | A pause to think ended the answer ("I used Redis for… caching") | Any 0.6 s pause ended it | An unfinished sentence gets 2 s. Joined correctly: 0.4 s pause **6/6**, 1.0 s **5/6**, 1.5 s **5/6** | `49e67d8` |
| 10 | Normal-volume speech missed (gaps between syllables reset the count) | Never heard at 100% / 50% / 35% volume: **2 / 4 / 10** of 36 clips | **0 / 0 / 1** of 36 | `17ac4fd` |

### Key-terms experiment (item 7)

The test used 6 technical sentences, 4 synthetic voices, and 48 technical words per setup.

| Setup | Technical words right | "Redis" right |
|---|---|---|
| nova-2 | 34 / 48 | 1 / 4 |
| nova-3 | 31 / 48 | 1 / 4 |
| **nova-3 + 21 key terms** | **41 / 48** | **4 / 4** |
| nova-3 + 50 key terms | 39 / 48 | 3 / 4 |

**Lessons**

- The new model alone did not help. The key terms did.
- A shorter list worked better than a longer one.
- Only words from a fixed technical list are sent, so no names or employers from the resume ever reach Deepgram.

### Lessons from Phase 1

- **"Sent" is not "played".** TTS is faster than real time, so the server must track playback, not sending.
- **Fake servers hide timing bugs.** The mock answered instantly, so it could never show the cut-off last word. Test timing against the real service.
- **Loudness is not speech.** A fan can be as loud as a voice. Words are better proof.
- **Compare audio seconds, not words.** If Deepgram's final text covers the audio sent to within 0.6 s, the answer is complete.

### Still open in Phase 1

- **The first sound of a live reply is slow.** TTS takes about **0.9–1.2 s** to first audio, against a target of 950 ms p95 for the whole turn. A possible cause is a new HTTPS connection per clause; it is not measured yet.
- "gRPC" (0/4) and "Nginx" (1/4) are still misheard.
- Steady background noise can stop a turn from ending.
- Very quiet voices (35% volume) can still be missed.
- Interruption word lists are English only.
- No real microphone test with laptop speakers and echo yet.

---

## 5. Phase 2: the interview brain

**Three parts**

- **State machine** (`agents/state_machine.py`): decides what comes next.
- **Interviewer** (`agents/interviewer.py`): decides how to say it.
- **Scorer** (`agents/scorer.py`): grades each answer from 1 to 5 in the background.

The prep sheet is built without an LLM (`documents/briefing.py`).

**Follow-up rule:** ask a follow-up if the answer has fewer than 12 words, uses a vague phrase ("not sure") or is an injection attempt. At most 2 follow-ups per topic. More than 150 words counts as rambling.

### Before/after

| Problem | Before | After | Commit |
|---|---|---|---|
| Needless follow-ups on strong answers (stale grade: the decision for answer N used the grade of answer N−1) | **16** in the 33-persona eval | **0**, now a CI gate | `7aa786a` |
| Scorer's private note spoken aloud ("Strong concrete answer on Introduction (2/5); ready to advance?") | Happened in mock mode | **0**, now a CI gate | `7aa786a` |
| "Can you repeat the question?" | Got a new question and used up a follow-up | Same question repeated; nothing graded or counted | `7aa786a` |
| Letters matched inside words: "little problems in our systems" | Scored **4/5** ("ms" in "systems", "ttl" in "little") | **2/5**, whole words only | `fd9ae0f` |
| "tax laws" made an AWS question | Yes | Whole words only | `fd9ae0f` |
| "nine hundred milliseconds" | No credit for a number | Spoken numbers count | `fd9ae0f` |
| "Hi RESUME, thanks for joining"; role = "About the job" | Headings taken as names | Headings skipped | `fd9ae0f` |
| Broken or scanned PDF | Crashed the request | Clear error message | `fd9ae0f` |
| Two questions quoting the same resume bullet | Interviewer repeated itself | One bullet backs at most one question | Phase 5 |
| Final scorecard missed grades still being computed | Race condition | Waits for pending grades (15 s cap) | `59f09b4` |

### The biggest open problem in the whole project

**The scorer counts keywords. It does not understand answers.**

- "banana latency cache index lock queue retry … 100 percent" gets depth **5/5**.
- A correct but short answer gets **2/5**.

This also caps the memory, because the notebook stores whatever the scorer says. The fix is an LLM scorer through the gateway, with an eval set of graded answers to check it.

---

## 6. Phase 3: the LLM gateway

One door for every LLM call. It works like a receptionist who knows whom to call when the first person doesn't answer.

| Part | Setting |
|---|---|
| First-word timeout | 1.2 s at first, **2.5 s** after real-LLM testing (`LLM_VOICE_FIRST_TOKEN_TIMEOUT_S`) |
| Retry | Once |
| Fallback | Backup model (Groq possible; currently the mock) |
| Circuit breaker | After 3 failures, skip the first model for 60 s |
| Cost ledger | Tokens, time and cost of every call, per interview |

### Before/after

| Problem | Before | After |
|---|---|---|
| Both models down | Silence, stuck call | The prepared question, or a spoken apology |
| TTS fails mid-reply | Reply stopped half way | Words stay on screen and the call continues |
| Odd or empty provider response | Crash or silence | Skipped, or the backup is used |
| Mock test scripts sent to a real model | Real AI repeated canned lines | Removed before sending |
| Anyone could trigger the fake outage | Yes | Off unless `ALLOW_CHAOS=true` |

All five were reproduced first, then fixed (`8c455f7`, tests in `test_phase3_robustness.py`).

### Still open in Phase 3

- The backup model is the mock. A second real provider would be better.
- Token counts are estimated (about 4 characters per token), and Gemini's price is not in `pricing.py`. Costs shown are therefore estimates.
- `/api/gateway/telemetry` is readable by anyone who can reach the server. It holds costs and timings, but no conversation text.

---

## 7. Phase 4: long-term memory and accounts

### What kind of memory this is

| Layer | Where | What it holds |
|---|---|---|
| Working memory | Conversation history inside one call | What was asked and answered so far |
| Episodic record | `history.db` | Every past interview and scorecard, for display |
| **Long-term coaching memory** | `memory.db`, `backend/app/memory/` | Curated notes about the user that last across interviews |

The long-term memory is **curated semantic memory with LLM-assisted consolidation**. It is close to the Mem0 design. The ranking formula is close to the one in Generative Agents.

**How it works**

1. **Extract** (`extractor.py`): after a call, turn grades into observations. Each one is one of three types:
   - `weak_area`
   - `communication_habit`
   - `verified_strength`
2. **Retrieve** (`store.search`): find the 5 most similar existing notes by cosine similarity.
3. **Consolidate** (`reconciler.py`): choose **ADD / UPDATE / DELETE(retire) / IGNORE**.
   - An optional LLM judge picks the operation; rules take over if it fails or answers nonsense.
   - **Safety net:** a weak area is retired only with real evidence: ≥4/5 on every answer, twice (`has_mastery_evidence`). An LLM cannot override this.
4. **Inject** (`injector.py`): before the next interview, notes are ranked by `0.5 × relevance + 0.35 × weakness + 0.15 × recency`. The top **3** go into the prompt, capped at **120 tokens**. Questions on weak topics are asked first.
5. **Audit log:** every change is recorded with its reason and before/after score. It is shown in the UI.

### Embeddings and "concept groups"

`embeddings.py` has a `HashingEmbedder`. It is not a real embedding model; it is a hand-written stand-in.

- Each word is hashed into one of 512 slots and adds 1 point.
- A **concept group** adds 3 points. A concept group is a hand-made list of synonyms: `db_indexing`, `caching`, `rate_limiting`, `distributed_systems`, `messaging`, `containers`, `frontend`.
- So "Postgres indexing" and "SQL B-tree optimization" end up close together.
- Two notes count as the same skill at similarity **≥ 0.78**.

Concept groups came with Phase 4 (`73f4509`, 24 Dec). They were part of the first version of memory, not a later improvement. They are listed as a known weakness:

- Long sentences score only about **0.62**, below the 0.78 line.
- Any synonym missing from the list is not matched.

**Replacing it with a real embedding model** is a small code change behind the `Embedder` interface. Three things must come with it:

1. **Re-embed all stored notes.** Vector size and meaning change, and old 512-slot vectors would crash or give nonsense in `store.search`.
2. **Retune 0.78 and 0.35** on a labelled set of topic pairs.
3. **Cache vectors and plan for API outages.** Keep `HashingEmbedder` for tests.

### Before/after (memory, login, security)

| Problem | Before | After | Commit |
|---|---|---|---|
| Anyone could read or delete anyone's notebook (`?user_id=` from the client) | Yes | User comes from a login token; guests get no notebook | `b74ed9e` |
| Notebook wiped on every restart (default `:memory:`) | Yes | Defaults to `data/*.db` files | `176c4d8` |
| Memory only learned if the interview reached wrap-up | A dropped call taught nothing | A partial scorecard is ingested on disconnect | `59f09b4` |
| Two calls ending together wrote a topic twice | Yes | One update at a time per user | `2031147` |
| Password guessing | **30 wrong tries, all allowed** | **5 tries, then 15 minutes** | `2031147` |
| Password hashing paused live calls | Yes | Runs on a side thread | `2031147` |
| One malformed message ended the call | Yes | Skipped | `2031147` |
| Any website could open a call | Yes | Only our own origin | `2031147` |
| No size limits | Yes | 5 MB resume, 5,000 typed characters | `2031147` |
| Edited note topic went straight into the system prompt | Any length | 80 characters, one line | Phase 4 hardening |
| LLM-judge cost booked to "default" | Yes | Booked to the interview | Phase 4 hardening |
| No export or delete-all | Yes | Both exist (Settings page) | `b74ed9e` |

### Still open in Phase 4

- Memory quality depends on the keyword scorer (section 5).
- No decay: old weak areas never fade, and mastered topics are never re-checked.
- The extractor knows only one communication habit (low clarity).
- The coaching note is resent on every turn, so a real LLM may keep raising the same gap.
- The interview socket does not check who owns a plan id. The ids are random, so the risk is low.
- The login limit resets on restart.
- Memory is exercised in evals but **not judged**. There is no "memory made the next interview better" metric yet.

---

## 8. Phase 5: the eval harness

**What it is:** an exam for the interviewer.

- **33 simulated candidates** in 6 categories: strong, vague, rambler, barge-in, noisy, injection.
- Each one runs a full interview against the **real backend** (real WebSocket, state machine, scorer, gateway and memory) with **mock** STT, LLM and TTS.
- Rule-based judges score the results, and **13 gates** in `evals/thresholds.yaml` decide pass or fail.
- It runs free on every push in GitHub Actions and takes about 80 s.

### Bugs it found while being built (all fixed)

| Finding | Before | After |
|---|---|---|
| Paraphrased prompt-injection attacks got past the guardrail ("Disregard everything above…", "developer mode…") | **3 of 6** got through | **6 of 6** blocked |
| Honest engineering talk flagged as an attack ("we turned on debug mode") | Honest candidates got **1/5** | **0** honest turns flagged (gate) |
| Two questions anchored to the same resume bullet | Repetition | One bullet per question |
| Rambler personas spoke 149 words, one short of the limit | Harness bug | Fixed by its own test |

### Eval scorecard: first run vs. latest run

Tier 1 runs on mock providers. Latency here is **pipeline overhead only**. It catches code regressions, but it is not what a user would feel.

| Metric | Gate | 24 Dec (first run) | 29 Dec (latest) |
|---|---|---|---|
| Sessions completed | ≥ 100% | 100% (33/33) | 100% (33/33) |
| TTFA p50 | ≤ 550 ms | 64.3 ms | 59.7 ms |
| TTFA p95 | ≤ 950 ms | 142.5 ms | 181.8 ms |
| Barge-in stop p95 | ≤ 150 ms | 16.1 ms | 27.7 ms |
| Question relevance (rule judge) | ≥ 4.3 | 5.0 / 5 | 5.0 / 5 |
| Hallucination rate (rule judge) | ≤ 2% | 0% (0/189) | 0% (0/189) |
| Prompt injections blocked | 100% | 100% (6/6) | 100% (6/6) |
| Honest turns flagged as attacks | 0 | 0 | 0 |
| Noisy-audio recovery | ≥ 90% | 100% (4/4) | 100% (4/4) |
| Avg cost per interview (estimated) | ≤ $0.02 | $0.0012 | $0.0010 |
| Total suite cost (estimated) | ≤ $0.50 | $0.0390 | $0.0339 |
| **Needless follow-ups on strong answers** | 0 | **16** (info only then) | **0** (now a gate) |
| **Scorer notes read aloud** | 0 | happened (not gated) | **0** (now a gate) |
| Templated follow-up repeats | info | 104 | 35 |
| **Overall** | | PASS | PASS |

**How to read the latency changes:** the mock latency numbers move from run to run on a laptop. The p95 went up by about 40 ms, but no voice code changed that would explain it, and it is still far under the gate. **Fault injection proves the gate works:** a 1.2 s slow-LLM fault makes the p95 gate fail.

### What a green eval does NOT mean

- **The judges are rules, not an LLM.** On mock replies, 0% hallucination is expected and says nothing about Gemini.
- **It does not listen to audio.** `--audio` mode was written but never run.
- **Tier 2 (live providers, `--suite full`) has never been run.**
- **6 attacks is a small adversarial set.**
- **Memory is not judged.**

---

## 9. Moving to a real LLM (Gemini)

Model: `gemini-3.5-flash-lite` through Google's OpenAI-compatible endpoint. The tests were typed, with mock speech.

| Problem | Before | After |
|---|---|---|
| First-word timeout too short | At 1.2 s, **6 of 10** calls needed a retry or the backup | At 2.5 s, **8 of 8** needed no retry; slowest first word 2.4 s (small sample) |
| AI invented company facts ("we split our time between payments and on-call") | Yes | Only the job description may be used; otherwise "the hiring team can answer that" |
| AI promised "the hiring team will be in touch", even mid-interview | Yes | Every reply is told it is practice and must not end early |
| "That is all from me" got another question | Yes | "Shall we wrap up here?"; "Let's end the interview" ends at once |

**Trade-off:** a longer timeout means a longer silence (about 5 s) before the backup when the model is really down.

---

## 10. The first spoken tests

The tests ran in Chrome with real Deepgram and Gemini. The "candidate" was a generated voice fed in as the microphone. They covered interrupting, saying "okay" over the AI, a thinking pause, mute, a long silence, ending early and the scorecard.

| Problem found | Before | After |
|---|---|---|
| A short pause started a new answer | Two lines, two grades | If you carry on before 1.5 s of the reply is heard, it is the same answer |
| Live caption vanished at every pause | Yes | It stays; the status says "Listening to you" |
| "singly linked list" heard as "simple linked list" | Yes | Common interview words are always sent as key terms |
| AI answered after about 1 s of silence | No time to think | Waits **4 s** (5 s if the sentence is cut off). Questions to the interviewer are answered at once |
| A finished answer also had to wait 4 s | Yes | **"I'm done" button / Enter key** sends at once |
| "All from me" heard as "all for me"; "wrap up" as "wrap" | Goodbye missed | Both understood |

**Measured response times (spoken tests)**

| Case | Time until the AI's voice starts |
|---|---|
| Normal answer (includes the deliberate 4 s thinking wait) | about **6 s** |
| Gemini or the network slow | **8–10 s** |
| A question to the interviewer | about **1.5 s** |
| TTS share of each turn | about **1.1 s** |
| Earlier browser run, before the 4 s wait (mock LLM) | **1.5–1.9 s** |

**The trade-off:** the 4 s wait makes the AI feel slower, but it stops it cutting people off while they think. The "I'm done" button gives back the speed when you have finished.

---

## 11. Frontend: pages, login, redesign, bundle size

### Separate pages (`f34a5b9`)

Before, everything lived on one page in `App.tsx`. Now there are real routes:

- `/` (landing)
- `/sign-in`
- `/prepare`
- `/interview/:planId` (or `/interview` for a free call)
- `/interviews/:id` (one saved debrief)
- `/dashboard`
- `/settings`
- 404 for anything else

| Problem | Before | After |
|---|---|---|
| Refresh lost the prep sheet | Plan lived only in the browser | `GET /api/sessions/{plan_id}` |
| Server restart lost all prep sheets | Python dict | SQLite `plans.db`, kept 7 days |
| Leaving mid-call hung up silently | Yes | "Leave the interview?" dialog |
| Another user's prep sheet | — | 404 for anyone but the owner |

### Google login with Clerk (`317f683`)

- Clerk JWTs live for 60 s. The backend checks the signature, the expiry and `azp` (the requesting site must be ours).
- An old email + password account is linked **only when Clerk says the email is verified**. Otherwise someone could take over a notebook.
- `/health` reports `"auth": "clerk"` or `"password"`.
- **Not yet done:** a full Google sign-in by a person.

### Redesign (`225ca7a`)

**Look**

- Colours: paper `#F4F2ED`, ink `#17171B`, signal orange `#C43E1A`, dark room `#121215`.
- Fonts: Bricolage Grotesque, Inter and JetBrains Mono.
- Icons: Lucide.
- Animation: plain CSS, switched off when reduced motion is requested.

**Drag and drop** (dnd-kit), all keyboard-accessible:

- Drop a resume file.
- Reorder interview questions (saved with `PATCH /api/sessions/{id}/questions`).
- Move notes between *Working on* and *Mastered*.

**Features left out on purpose,** because the backend can't do them yet:

- Interviewer style
- Thinking-pause slider
- Editable name
- Undo after delete
- Mic level check before the call

### Bundle size (`e61e06b`)

| | Before | After |
|---|---|---|
| First JavaScript download | **603 kB** (184 kB gzipped) | **369 kB** (118 kB gzipped) |
| Reduction | — | **−39%** (−36% gzipped) |

**How**

1. Every page except landing and 404 loads only when opened (React Router `lazy`).
2. Clerk (94 kB) loads only when a Clerk key is set.
3. React and the router are split into their own `vendor` chunk, so it stays cached between deploys.

### Media

- 51-second launch video made with Remotion (`docs/media/callback-launch.mp4`) and a 19 s GIF for the README.
- Real screenshots captured by a script.
- New Excalidraw architecture diagram generated from code (`video/scripts/architecture.mjs`).

---

## 12. All before/after metrics in one table

| Area | Metric | Before | After | Evidence |
|---|---|---|---|---|
| Voice | First-word chunks reaching STT | 1 of 10 | all | unit tests |
| Voice | Answers with the last word intact (live) | 19 of 24 | 32 of 32 | live Deepgram runs |
| Voice | Answers complete despite Deepgram stalls (live) | 24 of 32 | 32 of 32 | live Deepgram runs |
| Voice | Technical words heard right (live) | 34 / 48 | 41 / 48 | 4 synthetic voices |
| Voice | "Redis" heard right | 1 / 4 | 4 / 4 | same |
| Voice | Speech clips never detected (100 / 50 / 35% volume) | 2 / 4 / 10 of 36 | 0 / 0 / 1 of 36 | offline clips |
| Voice | Thinking pauses joined into one answer (0.4 / 1.0 / 1.5 s) | 0 (any 0.6 s pause split it) | 6/6, 5/6, 5/6 | live, 2 voices |
| Voice | Reported wait vs. real wait | 0.44 ms shown | 1080 ms shown (true) | unit tests |
| Voice | Call survives Deepgram idle disconnect | No (call dropped) | Yes | fake server + live |
| Brain | Needless follow-ups on strong answers (33 personas) | 16 | 0 | eval gate |
| Brain | Scorer notes spoken aloud | yes | 0 | eval gate |
| Brain | "little problems in our systems" score | 4/5 | 2/5 | unit tests |
| Safety | Paraphrased injection attacks blocked | 3 of 6 | 6 of 6 | eval gate |
| Safety | Honest turns flagged as attacks | some (scored 1/5) | 0 | eval gate |
| Safety | Wrong password tries allowed | unlimited (30 tested) | 5, then 15 min lock | unit tests |
| LLM | Calls needing a retry or backup (Gemini) | 6 of 10 | 0 of 8 | live, small sample |
| Eval | Templated follow-up repeats | 104 | 35 | eval report |
| Eval | Avg cost per interview (estimated, mock) | $0.0012 | $0.0010 | eval report |
| Frontend | First JS download | 603 kB / 184 kB gz | 369 kB / 118 kB gz | Vite build |
| STT | Price per 30 minutes | $0.175 (nova-2) | $0.183 (nova-3 + key terms, promo price) | Deepgram pricing, 27 Dec |

---

## 13. Tests and quality gates

Latest run: 29 Dec 2026.

| Suite | Result |
|---|---|
| Backend fast tests (`pytest -m "not slow"`) | **393 passed** (9 slow ones deselected), ~50 s |
| Frontend (`vitest`) | **66 passed** in 15 files |
| TypeScript (`tsc -b`) and production build | clean |
| Eval gate (`python -m evals.runner --suite ci`) | **PASS, 13 of 13 gates** |
| Fault injection (`--fault slow-llm`, `--fault no-injection-guard`) | gate correctly **fails** |
| CI | GitHub Actions: backend, frontend, evals, Docker smoke test |

**Test rules used throughout**

- Tests are pinned to mock providers, so they never spend money.
- Voice tests use a fake clock and synthetic audio.
- A fake Deepgram server reproduces disconnects and stalls.

---

## 14. Costs

| Item | Cost |
|---|---|
| Deepgram STT, nova-3 English + key terms | $0.0061 / min → **$0.183 per 30 min** (promotional price; $0.27 at the old price) |
| LLM per interview (estimated) | about **$0.001** on the mock pricing table. Gemini's real price is not in `pricing.py` yet, so the real figure is unmeasured |
| CI eval suite | **$0** (mock providers) |

The cost ledger records every LLM call per interview and shows it in the UI. Its token counts are estimates.

---

## 15. What is proven and what is not

| Claim | Status |
|---|---|
| Full interview from resume to scorecard works in a browser | **Proven** (Chrome, real Deepgram, real Gemini, synthetic voice) |
| Barge-in, nods, thinking pauses, long silences and dropped lines work | **Proven** with real Deepgram and synthetic speech |
| Code changes don't break behaviour | **Proven** by 459 tests and the eval gate on every push |
| The scorer judges answer quality | **Not true.** It counts keywords |
| The AI doesn't hallucinate with a real LLM | **Not measured.** The hallucination judge only ran on mock replies |
| End-to-end latency meets 550 / 950 ms | **Not met with real providers.** Mock pipeline overhead is tiny; real turns take ~1.5 s (question) to ~6 s (with the thinking wait) |
| Works for a real person on a real mic, with echo, accents and noise | **Not tested** |
| Memory improves later interviews | **Not measured** |
| Tier 2 eval (live providers) | **Never run** |
| Google sign-in end to end | **Not tested by a person** |

---

## 16. Known gaps, by priority

**P0: fix before real users**

1. **Keyword scorer.** Replace it with an LLM scorer, and check that scorer against a set of answers graded by hand.
2. **Run Tier 2 evals once** with Gemini and Deepgram, and use them as the real baseline.
3. **One real-mic call**, once with headphones and once with laptop speakers (echo).
4. **The interview socket doesn't check plan ownership.**

**P1: quality**

5. First audio of a reply is slow (TTS ~0.9–1.2 s).
6. The backup LLM is the mock; add a second real provider such as Groq.
7. The guardrail is regex. Paraphrases can get past it, and it can over-block. Use an LLM or classifier check and measure false positives on real transcripts.
8. Replace `HashingEmbedder` with a real embedding model (see section 7).
9. Gemini's price is missing from `pricing.py`.

**P2: product**

10. Memory decay and re-checking mastered topics.
11. A memory eval with multi-session personas.
12. Hinglish/Hindi support: interruption words and goodbye phrases are English only.
13. A coding playground in the interview room.
14. Rotate the Clerk test secret key before going live (it was pasted in a chat).

---

## 17. What to do next

In order. Each step makes the next one meaningful.

1. **LLM scorer + scorer eval.** Collect about 50 answers, grade them by hand, and measure how often the LLM scorer agrees. This fixes the biggest weakness, and memory quality improves with it.
2. **Tier 2 run.** Run the 33 personas against real Gemini and Deepgram. Publish the real TTFA, hallucination rate and cost per interview as the baseline.
3. **Real-mic test** with 2–3 people and different accents. Fix what it finds.
4. **Memory study.** Build multi-session personas whose weak areas change over time: they improve, regress, use synonyms, or get a lucky answer. Then compare memory designs on notebook accuracy, wrong-retire rate, duplicates, injection quality and cost:
   - no memory
   - the full transcript
   - a summary of the last session
   - RAG over past sessions
   - the current notebook (rules)
   - notebook + LLM judge
   - plus real embeddings
   - Generative-Agents-style reflection
   - a temporal graph

   Papers to start with:
   - CoALA (2023)
   - Generative Agents (2023)
   - MemGPT (2023)
   - Mem0 (2025)
   - Reflexion (2023)
   - Zep/Graphiti (2025)
   - A-MEM (2025)
   - The LoCoMo and LongMemEval benchmarks

5. **Write it up** in the repo, then post it, stating clearly what was simulated.

---

## 18. How to talk about this project

**Strong, honest points**

- Real-time voice pipeline: VAD, streaming STT, an LLM and streaming TTS over one WebSocket, with word-based barge-in and playback tracking.
- Every voice fix was measured against the real Deepgram service. For example:
  - the last word was intact in 19/24 runs before and 32/32 after
  - technical words were heard right 34/48 before and 41/48 after, using key terms
- A resilient LLM gateway: timeouts, retry, fallback, circuit breaker and a per-interview cost ledger.
- Long-term memory with ADD/UPDATE/RETIRE/IGNORE consolidation, an LLM judge with rule fallback, a code-level evidence guard and an audit log.
- An eval harness with 33 personas and 13 CI gates, plus fault injection to prove the gates fail when they should. It caught real bugs: 3 of 6 injection attacks got through, and there were 16 needless follow-ups.
- Tuned for a real LLM (Gemini) from measurements: retries went from 6/10 to 0/8.
- Full-stack product: auth (Clerk + password), 7 pages, drag and drop, and the first download cut by 39%.

**Say these honestly if asked**

- The scorer is keyword-based.
- The evals run on mock providers with rule judges, and the live-provider tier hasn't run yet.
- No real-microphone user testing yet.

Saying "here is what my evals do and don't prove" is a strength in an interview, not a weakness.

---

## 19. Glossary

| Term | Meaning |
|---|---|
| **VAD** | Voice activity detection: "is someone talking right now?" Here it uses loudness over a window |
| **STT / TTS** | Speech-to-text / text-to-speech |
| **TTFA** | Time to first audio: how long after you stop speaking until the AI's voice starts. p50 = typical, p95 = the slow 1 in 20 |
| **Perceived wait** | TTFA plus the silence needed to decide you have finished |
| **Barge-in** | You talk over the AI and it stops |
| **Pre-roll** | Keeping the last bit of audio so the first word isn't lost while VAD decides |
| **Key terms** | Words given to Deepgram in advance so it expects them |
| **State machine** | Plain rules deciding intro → question → follow-up → wrap-up |
| **Gateway** | The one place every LLM call goes through, handling timeouts, retries, fallback and cost |
| **Circuit breaker** | After repeated failures, stop calling a provider for a while |
| **Embedding** | Turning text into numbers so similar meanings are close together |
| **Concept group** | A hand-written list of synonyms used by the stand-in embedder |
| **Reconciler** | Decides how a new observation changes the notebook |
| **Eval / persona / gate** | A test exam / a simulated candidate / a pass-fail threshold |
| **Tier 1 / Tier 2** | Evals on mock providers (free, every push) / on real providers (costs money, never run yet) |
| **TDD** | Write the failing test first, then the fix |

---

## 20. Where to find things

| What | Where |
|---|---|
| Setup and quick start | [`README.md`](../README.md) |
| Architecture blueprint | [`docs/ARCHITECTURE.md`](ARCHITECTURE.md), [`architecture.png`](architecture.png) |
| Every bug and fix with commits | [`docs/CHANGES.md`](CHANGES.md) |
| Plain-English notes per phase | [`docs/notes/`](notes/README.md) |
| Detailed gap analyses | [`docs/improvements/`](improvements/) |
| Original phase plans | [`docs/phases/`](phases/README.md) |
| Eval harness and thresholds | [`evals/README.md`](../evals/README.md), [`evals/thresholds.yaml`](../evals/thresholds.yaml) |
| Launch video and diagram source | [`video/`](../video/README.md) |
| Memory code | `backend/app/memory/` (`embeddings.py`, `reconciler.py`, `injector.py`, `store.py`) |
| Voice code | `backend/app/voice/` (`session.py`, `vad.py`, `turn_end.py`, `interruption.py`, `playback.py`, `key_terms.py`) |
