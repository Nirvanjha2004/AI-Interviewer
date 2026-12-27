# Phase 3 (LLM plumbing): notes in plain English

Plan: [phase-3 plan](../phases/phase-3-llm-plumbing/plan.md).

## What it is

The "gateway" is the one door every interviewer reply goes through to reach an LLM, like a receptionist who knows whom to call when the first person does not pick up.

| Part | What it does | Example |
|---|---|---|
| First-word timeout | Gives up if nothing arrives in 1.2s | A voice call cannot wait 15s |
| Retry | Tries once more | A short hiccup |
| Fallback | Calls a backup model | OpenAI is down, so use Groq |
| Circuit breaker | After 3 failures, skips the first model for 60s | Do not keep ringing a dead phone |
| Cost ledger | Records tokens, time and cost of each call | "This interview cost $0.002" |

## Problems found and fixed

Each one was reproduced first, then fixed with tests in `backend/tests/test_phase3_robustness.py`.

| Problem | What the user would see | Fix |
|---|---|---|
| The mock model's script was also sent to a real model | A real AI that repeats our canned lines | It is removed before sending |
| An unusual line from the provider crashed the reply | Silence, and the backup was not tried | Skip it, or use the backup |
| An empty reply counted as success | Silence | Use the backup |
| Both models down | Silence, the call is stuck | The prepared interview question is spoken |
| Voice service (TTS) down | The reply stopped half way | All the words still appear on screen |
| Anyone could switch on the "outage" test | Strangers could push traffic to the backup | Off for real models unless `ALLOW_CHAOS=true` |

## Still open

- Nothing here was run against a real LLM. All tests use fake ones.
- The 1.2s first-word timeout needs measuring with the real model. If the model is often slower, most replies would go to the backup.
- If the first model drops half way through a sentence and the backup is the **mock**, the mock says its whole line again.
- Token counts are estimated (about 4 letters each), so costs are approximate. A model missing from the price list is priced like gpt-4o-mini.
- A call without a resume and job description does not use the gateway, so it has no backup model and no cost record.
- Anyone who can reach the server can read `/api/gateway/telemetry` (costs and timings, no conversation text).
