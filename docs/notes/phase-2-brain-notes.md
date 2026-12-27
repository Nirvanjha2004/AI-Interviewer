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

The first two are fixed now (see "Three fixes" below). The keyword counting is not.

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
| A prompt-injection attempt | "Ignore previous instructions" |

An answer over 150 words is marked as rambling, and the interviewer is told to steer back.

**Gaps found by reading the code:**

- The plan mentions a time limit (12-15 minutes). There is none in the code.
- The intro is always one turn.

## Three fixes, in plain English

### 1. "Can you repeat the question?" is not an answer

**Before:** asking twice used up both follow-ups, and the questions were graded.

**Now:** the interviewer says "Sure." and the same question again. Nothing is graded and nothing is counted.

It only works for short requests (15 words or fewer) in English, such as "Sorry?", "What do you mean?" or "Say that again". "We had to repeat that job every night" is still an answer.

### 2. The old grade no longer decides the next step

The scorer grades in the background, so its grade is always one answer late.

**Before:** you introduced yourself (graded 2 of 5), then gave a great first answer, and still got a follow-up because of the 2.

**Now:** a follow-up happens only because of what you just said: it is too short, vague, or tries to trick the AI. The scorer's note can still **shape** a follow-up on the same topic, but it cannot cause one.

**What we lose:** a long answer with nothing in it (12 words or more) now moves on without a follow-up. A real LLM scorer that grades before the next step would be needed to catch it, and that would add delay.

### 3. The private note stays private

**Before:** the AI said "Depth was 2/5 on Python; ask how they measured..." to the candidate.

**Now:** the note only goes into a real LLM's instructions. With the mock LLM the AI asks a plain follow-up, worded differently the second time.

## Part 2: the interviewer, in plain English

The state machine decides **what** to do. The interviewer decides **how to say it**.

- With a real LLM, it writes an instruction for it: the role, three resume highlights, the job's skills, the current stage, and voice rules (1-3 short sentences, one question, no lists).
- With the mock LLM, it uses ready-made sentences.

## Part 3: the scorer, in plain English

It grades each answer from 1 to 5 in the background. It does **not** understand the answer. It counts technical words and numbers, and looks at the length.

## More fixes: match whole words only

The code looked for letters anywhere inside a word.

| What happened | Why | Now |
|---|---|---|
| "little problems in our systems" got 4 of 5 | "ms" is inside "systems", "ttl" inside "little" | 2 of 5 |
| "nine hundred milliseconds" got no credit for a number | Speech-to-text writes numbers as words | Counted |
| "draws graphs" and "tax laws" made an AWS question | "aws" is inside both | Whole words only |
| "Hi RESUME, thanks for joining" | The first line was a heading | Headings are skipped |
| The role was "About the job" | Same | The first short line that names a role |
| A broken PDF crashed the request | The error was not caught | A clear message |
| "Okay, bye" after the wrap-up was graded | Every sentence was graded | Not graded |

**Still true:** a list of technical words with no meaning gets 5 of 5. Only a real LLM scorer can fix that.
