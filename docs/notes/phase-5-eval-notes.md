# Phase 5 (eval harness): notes in plain English

Plan: [phase-5 plan](../phases/phase-5-eval-harness/plan.md). Older gaps: [follow-ups](../improvements/phase-5-eval-followups.md).

## What it is

An exam for the interviewer. 33 pretend candidates (strong, vague, rambling, interrupting, noisy, attacking) each do a full interview. The results are scored, and CI fails if a score drops below its limit.

```
33 pretend candidates → real backend (mock providers) → judges → PASS or FAIL
```

It costs nothing and runs on every push.

## What changed

| Change | Why |
|---|---|
| New gate: no follow-up on a strong answer | This was 16 before the Phase 2 fix, and is 0 now |
| New gate: the scorer's note is never spoken | So the old bug cannot come back unnoticed |
| "We turned on debug mode" is no longer an "attack" | Honest engineers got 1 of 5 |
| The relevance judge matches whole words | "laws" is not "AWS" |

## What a green result does **not** mean

- The interviewer and scorer are the mock ones, so it says nothing about a real LLM's quality.
- It does not listen to audio. Speech recognition and interruptions by voice are not covered here.
- The judges are rules, not an AI.

Tier 2, which uses real providers, has never been run.
