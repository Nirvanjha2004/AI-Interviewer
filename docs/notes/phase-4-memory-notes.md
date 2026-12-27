# Phase 4 (long-term memory and accounts): notes in plain English

Plan: [phase-4 plan](../phases/phase-4-long-term-memory/plan.md). Older gaps: [follow-ups](../improvements/phase-4-memory-followups.md).

## What it is

A coaching notebook per logged-in user. After an interview it writes down weak and strong topics. In the next interview, questions on weak topics come first.

```
Interview ends → grades → extractor → compare with notebook → ADD / UPDATE / RETIRE / IGNORE
Next interview → pick up to 3 relevant gaps → tell the interviewer
```

A weak topic is retired only after real proof: at least 4 of 5 on every answer, twice.

## Problems found and fixed

Tests: `backend/tests/test_phase4_robustness.py`.

| Problem | Example | Fix |
|---|---|---|
| Two calls ending together wrote "Redis" twice | Two tabs open | One at a time per user |
| Passwords could be guessed without limit | 30 wrong tries, all allowed | 5 wrong tries, then wait 15 minutes |
| Checking a password paused live calls | Hashing is slow on purpose | It runs on a side thread |
| One broken message ended the call | Text that is not JSON | Skipped |
| Any website could open a call from a visitor's browser | Would spend our Deepgram credit | Only our own site |
| No size limit on the resume file or typed answer | A huge upload | 5 MB and 5,000 characters |

## Still open

- Someone who knows your email can lock you out for 15 minutes by guessing wrong.
- The login limit resets when the server restarts.
- Scripts that are not browsers can still open a call: the call socket has no login.
- The notebook is only as good as the scorer, which counts keywords. A real LLM scorer is the next big step.
- Matching similar topics uses a simple hand-written method, not a real embedding model.
