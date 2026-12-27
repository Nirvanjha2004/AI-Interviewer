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
