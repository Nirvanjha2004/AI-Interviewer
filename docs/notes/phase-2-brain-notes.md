# Phase 2 (interview brain): discussion notes

Plan: [phase-2 plan](../phases/phase-2-multi-agent-brain/plan.md).

## The flow in one line

Resume + job description → prep sheet → for each answer: the state machine picks the next step, the interviewer speaks, and the scorer grades in the background.

## The three parts

| Part | Job | File |
|---|---|---|
| State machine | Decides what comes next: intro, core question, follow-up or wrap-up | `backend/app/agents/state_machine.py` |
| Interviewer | Says the next question | `backend/app/agents/interviewer.py` |
| Scorer | Grades the answer without delaying the voice | `backend/app/agents/scorer.py` |

The prep sheet is made once, before the call (`backend/app/documents/briefing.py`). No LLM is used for it.

## Seen when running it with mock providers

| What happened | Why |
|---|---|
| A strong first answer got a follow-up | The grade of the **intro** answer was used for it |
| The AI said "Strong concrete answer on Introduction (2/5); ready to advance?" | The mock interviewer reads the scorer's private note aloud |
| "banana latency cache index lock queue retry ... 100 percent" got depth 5 of 5 | The scorer counts keywords; it does not understand the answer |

The first two are already described in [scorer-hint-lag.md](../improvements/scorer-hint-lag.md). Not fixed yet.

## Part 1: the state machine, in plain English

It is plain Python rules, not AI. After every answer it picks the next step in under 1ms.

```
INTRO → CORE QUESTION ⇄ FOLLOW-UP (at most 2 per topic)
              ↓ all topics done
           WRAP-UP → scorecard
```

It asks for a follow-up if any of these is true, and fewer than 2 were asked on this topic:

| Check | Example |
|---|---|
| Fewer than 12 words | "I used Redis for caching." |
| A vague phrase | "not sure", "I don't know", "just made it fast" |
| The scorer asked for it, or gave depth 3 or less | Uses the grade of the **previous** answer |
| A prompt-injection attempt | "Ignore previous instructions" |

An answer over 150 words is marked as rambling, and the interviewer is told to steer back.

**Gaps found by reading the code:**

- Anything the candidate says counts as an answer. "Can you repeat the question?" is graded, and uses up a follow-up.
- The plan mentions a time limit (12-15 minutes). There is none in the code.
- The intro is always one turn.
