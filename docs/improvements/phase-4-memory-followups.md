# Phase 4 Long-Term Memory: follow-ups & things to know

**Status:** Partly fixed (items 1, 2, 4, 5, 6 done in Dec 2026) · rest proposed · **Found in:** Phase 4 build · Related: [scorer-hint-lag.md](./scorer-hint-lag.md)

Phase 4 works end to end (extract, reconcile, inject, UI, API) and is covered by automated tests. The items below are the gaps and risks I would want you to know about before relying on it. Ordered by priority.

## P0: fix before real users

### 1. No authentication: anyone can read or delete anyone's notebook
`user_id` is a plain query/form parameter. `GET/PATCH/DELETE /api/memory?user_id=alex` works for any caller who guesses the id. The "owner-scoped" 404s only compare against that same client-supplied value, so they stop accidents, not attackers. A notebook holds sensitive data (what someone is bad at).
**Fix:** derive `user_id` from a session/JWT on the server; never accept it from the client. Until then, do not expose the API publicly.
**Fixed:** email + password accounts with bearer tokens (`backend/app/auth/`); `/api/memory*` derives the user from the token. Guests get no notebook.

### 2. Notebook is lost on restart by default
`MEMORY_DB_PATH` defaults to `:memory:` (same as the cost ledger), so the "long-term" memory is wiped whenever the server restarts. `.env.example` sets `data/memory.db`, but a missing `.env` silently gives you amnesia.
**Fix:** default to a file path, and have tests pass `:memory:` explicitly.
**Fixed:** defaults are `data/*.db`; `tests/conftest.py` pins `:memory:`.

### 3. Memory quality is capped by the Scorer, which is a keyword heuristic
The Extractor trusts `technical_depth` from `ScorerAgent`, which counts words like "latency", "cache", "p95" and answer length. A buzzword-heavy wrong answer scores 5/5 and can retire a real weak area; a correct but terse answer scores 2/5 and creates a false one. Phase 4 faithfully stores whatever the scorer says.
**Fix:** make the Scorer LLM-backed (via the gateway), then re-tune mastery thresholds against real transcripts. See also scorer-hint-lag.md.

## P1: correctness & robustness

### 4. Ingestion only runs if the interview reaches wrap-up
It is triggered when the final scorecard is emitted. A dropped call, closed tab, or "End Call" mid-interview teaches the notebook nothing, even after 10 graded turns.
**Fix:** also ingest on disconnect from whatever evaluations exist (mark the session `partial`).
**Fixed:** `VoiceSession.close()` waits for in-flight grades, then ingests a `partial=True` scorecard (also saved to interview history).

### 5. Scorecard race can drop evaluations (inherited bug)
`emit_scorecard_after` is set on the last turn's scorer task only, so earlier scorer tasks still running can be missing from the scorecard (scorer-hint-lag.md, item 6). Memory ingestion reads that same scorecard, so the race now also loses memory observations. Also, ingestion runs inside that background task, so `VoiceSession.close()` cancels it if the socket closes at the wrong moment.
**Fix:** `await` all pending scorer tasks before compiling the scorecard and before ingesting.
**Fixed:** the final scorer task waits for the other pending grades (15 s cap); `close()` drains background tasks (10 s cap) instead of cancelling the wrap-up hook; emits after disconnect are dropped quietly.

### 6. LLM judge costs are booked to the wrong session
`LLMMemoryJudge` calls `gateway.stream_text(..., role="memory")` without `session_id`, so ledger rows land under `"default"` instead of the interview. The per-session cost the UI shows will under-count once `MEMORY_USE_LLM_JUDGE=true`. The judge path is also only tested with a mock provider, never a live one.
**Fix:** pass `session_id`/`turn_id` through `Reconciler.reconcile`; smoke-test against a real provider.
**Fixed (session_id only):** `Reconciler.reconcile` passes `session_id` to the judge and the gateway. A live-provider smoke test is still not done.

### 7. Reconciliation is not transactional or concurrency-safe
Observations are applied one by one, each committing separately. Two sessions for the same user finishing together (or a crash mid-loop) can leave a half-applied update, and two "ADD"s for the same new topic can race into duplicates.
**Fix:** one transaction per session ingest; serialize ingestion per `user_id`.
**Fixed (per user only):** one session at a time updates a notebook. It is still not one database transaction, and several server processes would need a database lock.

### 8. Edited `topic` flows into the interviewer's system prompt
`PATCH /api/memory/{id}` lets the user set any `topic`, and the injector puts topics verbatim into the Interviewer prompt. Self-inflicted today, but it is an untrusted-text-in-system-prompt path (and a real hole once `user_id` is spoofable, see #1).
**Fix:** length-limit and sanitize topics; or allow editing `summary` only.
**Fixed:** 80 characters and a single line. The words are not filtered: with login, a user can only affect their own interview.

## P2: quality & product

### 9. Embeddings are a hand-written stand-in
`HashingEmbedder` uses hashed words plus a small hard-coded concept map (indexing, caching, rate limiting, ...). It only handles short topic strings (long sentences score about 0.62 against the 0.78 threshold) and misses any synonym not in the map. Threshold and ranking weights (0.5 relevance / 0.35 weakness / 0.15 recency) are guesses, not tuned.
**Fix:** put a real embedding model behind the existing `Embedder` protocol, then tune threshold/weights on a labelled set of topic pairs (a natural Phase 5 eval).

### 10. Extractor is shallow
- Only one delivery habit exists (low average clarity). The "rambles for 90s" habit from the plan is not detected because `TurnEvaluation` has no word count or duration.
- Observations are per topic averages; they ignore trend within a session and which stage (core vs follow-up) the score came from.
- Noise detection is a regex list; a candidate saying "my cat" inside a real answer is flagged as noise, and novel small talk is not.
**Fix:** add `word_count`/`duration` to `TurnEvaluation`; consider an LLM extractor behind the same interface.

### 11. No decay or staleness handling
A weak area from 8 months ago ranks the same as last week's apart from the 14-day recency term, and "mastered" topics are never re-checked. Skills drift both ways.
**Fix:** decay confidence over time; occasionally re-probe mastered topics; show "last seen" in the UI.

### 12. The coaching note is resent on every turn
It sits in the system prompt for all non-wrap-up stages, so a real LLM may keep raising the same gap. The note says "one or two follow-ups" but nothing enforces it.
**Fix:** inject only for the stage where that topic comes up, or track "already probed this session" in the state machine.

### 13. Only technical weak areas drive question order
`prioritize_questions` reorders existing core questions; it cannot create a question for a remembered weak topic that the new JD/resume did not generate (and the briefing builder caps at 4 topics). Remembered gaps outside those 4 only appear via the note.

### 14. Privacy controls are minimal
Manual edit/delete per memory exists, but there is no "delete everything" or export, and the audit log keeps the topic text of deleted memories. For a tool storing weakness profiles, expect to want both.

## P3: housekeeping

- **UI not exercised in a browser.** `MemoryProfilePanel` passes `tsc` and its API helpers are unit-tested, but I did not run the dev server or click through it, and there are no component tests. `userId` is hard-coded to `"local"` in `App.tsx`.
- **Live-voice demo not done.** The plan's checklist is covered by websocket integration tests with mock STT/TTS/LLM, not a real mic session. The README marks Phase 4 "Done"; flip it back if you want that to wait for the manual demo.
- **`SQL` matches inside `PostgreSQL`** in `documents/briefing.py` `_extract_skills`, so JDs mentioning PostgreSQL get a spurious "SQL" topic that can crowd out a real one (it bit one of my tests). Pre-existing.
- **Slow integration tests:** `test_phase4_integration.py` drives three full interviews over the websocket (~17 s). Fine now; consider a faster fixture before Phase 5 adds 20-50 personas.
- **Line endings:** git warns that LF will become CRLF on every touched file. A `.gitattributes` (`* text=auto eol=lf`) would stop the noise.
