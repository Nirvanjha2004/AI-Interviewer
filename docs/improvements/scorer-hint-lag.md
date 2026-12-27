# Improvement: Silent Scorer hint is one turn stale

**Status:** Problems 1-5 fixed with TDD in `backend/tests/test_director_fixes.py`; problem 6 was fixed earlier · **Found in:** Phase 2 review · **Priority:** fix before the Scorer becomes LLM-backed

## What happened before the fix

The Scorer runs in the background (`VoiceSession._spawn_bg_scorer`, `backend/app/voice/session.py`) and never delays voice. Its result is stored in `InterviewStateMachine._latest_eval`. On the **next** candidate turn, `advance_after_candidate_turn()` reads it through `_consume_scorer_hint()`.

So the decision for the answer in turn N uses the grade of turn N-1:

| Turn | Candidate answers | Eval consumed by the decision |
|---|---|---|
| 1 | Intro | none |
| 2 | Q1 | grade of the **intro** answer |
| 3 | Q2 | grade of the Q1 answer |

The Phase 2 plan accepts this lag for the "whisper" (coaching text). The problem is that the same stale eval also gates the **follow-up decision**.

## Problems

1. **Intro grade triggers a wrong probe on Q1.** `state_machine.py:78` uses `ev.needs_probe or ev.technical_depth <= 3`. Intro answers are short, so depth is about 2 and the INTRO exclusion in `scorer.py` (`needs_probe`) is bypassed by the `technical_depth <= 3` half. A strong Q1 answer can still get a follow-up.
2. **Wrong-topic hint.** `_latest_eval` has no `turn_id` / `topic` check. A late eval for topic A can be applied while the machine is already on topic B.
3. **Out-of-order overwrite.** Two scorer tasks finishing out of order can leave an older eval in `_latest_eval`. Mostly theoretical with the heuristic scorer, likely with an LLM scorer.
4. **"Ready to advance" text is passed as `coaching_hint`** even when the next stage is a new core question.
5. **Mock reply speaks the whisper verbatim** (`interviewer.py:139-142`), e.g. "Depth was 2/5 on X; ask how...?". Not an issue with a real LLM, but visible in mock mode.
6. **Final scorecard race.** `emit_scorecard_after` is set only on the last turn's task (`session.py:234`). If earlier scorer tasks are still running, `compile_final_scorecard()` can miss evaluations.

## Proposed fix (keep voice non-blocking)

- Follow-up **trigger** comes only from the instant deterministic checks on the current answer (short, vague markers, injection, rambling). Remove `or ev.technical_depth <= 3` as a trigger.
- The scorer whisper is **coaching only**, and applied only if `ev.topic == current_topic` and `ev.stage != INTRO`. Otherwise drop it.
- Store evals keyed by `turn_id`; ignore an eval older than the one already stored.
- Before emitting the final scorecard, `await` pending scorer tasks with a timeout (reuse `wait_background_tasks`).
- Do not pass "ready to advance" whispers as hints; only probe-type whispers.

Rejected alternative: awaiting the scorer (about 300ms) before every decision. It gives a current-turn grade but breaks the zero-voice-lag design.

## Impact on later phases

| Phase | Impact |
|---|---|
| 3 (LLM gateway) | No blocker. The scorer is still heuristic. Once it moves to `gateway.complete_json(role="scorer")` (4-5s timeout), problems 2, 3 and 6 become real, so fix first. |
| 4 (long-term memory) | Reads final scorecard and per-turn evals, not the hint path. Problem 6 can drop evals, so fix it before this. |
| 5 (eval harness) | Probing-quality and scorer-relevance metrics will expose problems 1 and 2. Better to fix first so baselines are clean. |

## Tests to add (TDD)

- Intro eval with depth 2 does not trigger a follow-up on a strong Q1 answer.
- Eval for topic A is ignored when the machine is on topic B.
- Older `turn_id` eval does not overwrite a newer one.
- Final scorecard includes all turns even when an earlier scorer task finishes last.
