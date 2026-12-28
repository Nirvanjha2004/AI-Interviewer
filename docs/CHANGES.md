# What went wrong and what we changed

One record of every problem found and fixed from 25 to 28 December 2026.
Each row has the problem, the change and the commit (`git show <commit>` shows the code).
Longer explanations are in [docs/notes](notes/README.md).

## Voice loop (Phase 1, PR #1)

| Problem seen | What we changed | Commit |
|---|---|---|
| The AI's own greeting and buffered audio could not be interrupted | Interruption works until the browser finishes playing | `c6abe43` |
| The first word of an answer was lost, and reported wait times were too low | The start is sent to speech-to-text; the real wait is reported | `48b425e` |
| "Yeah" or a noise stopped the AI | Voice only pauses it; real words stop it | `b8f1a2f` |
| Deepgram closed the line during silence | Keepalive messages and reconnect | `1174329` |
| The last word of an answer was cut off | Wait for Deepgram's final text | `9f3720e` |
| Technical words were misheard | `nova-3` model and key terms from the resume and job | `513693c` |
| A late transcript lost half the answer | Wait up to 6 seconds and show "Still listening" | `e82b080` |
| A pause to think ended the answer | A sentence that looks unfinished gets 2 seconds | `49e67d8` |
| Speech at normal volume could be missed | Count loud chunks over a window and keep one second before it | `17ac4fd` |

## Interview brain (Phase 2, PR #2)

| Problem seen | What we changed | Commit |
|---|---|---|
| "Can you repeat the question?" got a new question | The same question is said again | `7aa786a` |
| The grade of an old answer decided the next step | Grades only shape the follow-up wording | `7aa786a` |
| The scorer's private note was spoken aloud | It only goes into the model's instructions | `7aa786a` |
| "little problems" counted as "ttl" and "ms"; "laws" counted as "AWS" | Whole words only | `fd9ae0f` |
| "nine hundred milliseconds" got no credit for a number | Spoken numbers count | `fd9ae0f` |
| "Hi RESUME"; the role was "About the job" | Headings are skipped | `fd9ae0f` |
| A broken or scanned PDF failed badly | A clear error message | `fd9ae0f` |

## LLM gateway (Phase 3, PR #3)

| Problem seen | What we changed | Commit |
|---|---|---|
| Both models down meant silence | The prepared question or a spoken apology is used | `8c455f7` |
| A text-to-speech error ended the reply | The words stay on screen and the call goes on | `8c455f7` |
| Odd or empty provider responses crashed | Skipped, or the backup is used | `8c455f7` |
| Mock test scripts were sent to real models | Removed before sending | `8c455f7` |
| Anyone could trigger the fake outage | Off unless `ALLOW_CHAOS=true` | `8c455f7` |

## Memory, login and security (Phase 4, PR #4)

| Problem seen | What we changed | Commit |
|---|---|---|
| Two calls ending together stored a topic twice | One update at a time per user | `2031147` |
| Unlimited password guessing | 5 wrong tries, then 15 minutes | `2031147` |
| Checking a password stalled live calls | Done on a side thread | `2031147` |
| One broken message ended the call | Skipped | `2031147` |
| Any website could open a call | Only our own site | `2031147` |
| No size limits | 5 MB resume, 5,000 characters typed | `2031147` |

## Eval harness (Phase 5, PR #5)

| Problem seen | What we changed | Commit |
|---|---|---|
| Fixed bugs could come back unnoticed | CI gates for needless follow-ups and spoken notes | `ca518f4` |
| "We turned on debug mode" was flagged as an attack | Only orders to the AI are flagged | `ca518f4` |

## Real model (Gemini) and spoken tests

| Problem seen | What we changed | Commit |
|---|---|---|
| 1.2 seconds was too short for the first word | 2.5 seconds, set by `LLM_VOICE_FIRST_TOKEN_TIMEOUT_S` | `6d620e2` |
| The AI invented facts about the company | It may only use the job description | `6d620e2` |
| "That is all from me" got another question | It asks "Shall we wrap up?"; a clear request ends at once | `6d620e2` |
| The AI promised "we'll be in touch", also in the middle | Every reply is told it is practice and not to end early | this branch |
| "All from me" was heard as "all for me", "wrap up" as "wrap" | Both are understood | this branch |
| Hanging up mid-reply logged a long error | The late message is dropped quietly | this branch |

## Found by the first real microphone test

| Problem seen | What we changed | Commit |
|---|---|---|
| A short pause started a new line and a new answer | If you carry on before the reply is really heard (under 1.5 seconds of it), the same answer and line continue. The half answer is not graded and the interview does not move twice | this branch |
| The live caption vanished at each pause | It stays, and the status says "Listening to you" while words are arriving | this branch |
| "singly linked list" was heard as "simple linked list" | Common interview words are always given to Deepgram as key terms | this branch |
| The AI answered after about a second of silence, leaving no time to think | It waits 4 seconds (5 if the sentence is cut off). Carrying on joins the same line. A question to the interviewer is answered at once. Set by `TURN_WAIT_MS` and `UNFINISHED_WAIT_MS` | this branch |
| With the 4 second wait, a finished answer also had to sit through it | An "I'm done" button, or the Enter key, sends the answer at once | this branch |

Limits: after more than 1.5 seconds of the reply has played, speaking again is a new answer. A very quick "wait, repeat that" in that first moment is joined to your answer instead.

## How it was tested

- Backend and frontend unit tests, and the eval gate with 33 pretend candidates.
- Calls in Chrome with real Deepgram and Gemini. The "candidate" was a generated voice fed in as the microphone.
  It covered interrupting, saying "okay" over the AI, a thinking pause, mute, a long silence, ending early and the scorecard.
- **Not tested:** a person with a real microphone, speakers that echo, accents and background noise.

With the 4 second wait, the AI usually starts speaking about 6 seconds after the candidate stops.
When Gemini or the connection is slow it can be 8 to 10 seconds. A question to the interviewer is answered in about 1.5 seconds.
Text-to-speech takes about 1.1 seconds of each turn.

## Separate pages (frontend)

| Problem seen | What we changed | Commit |
|---|---|---|
| Everything was on one page, with no room for interview tools | Home, Prepare, Interview, Dashboard and 404 pages | `f34a5b9` |
| A refresh or a server restart lost the prep sheet | Saved in SQLite, reloaded with `GET /api/sessions/{plan_id}` | `f34a5b9` |
| Leaving mid-call hung up without asking | A "Leave the interview?" box | `f34a5b9` |
| Only email + password login | Google login through Clerk; old accounts linked by verified email | `317f683` |

## Still open

1. The scorer counts keywords, so a list of technical words scores well. It needs a real model as judge.
2. Speech-to-text still mishears some words ("Redis" as "release", "Postgres so" as "Postgresso").
3. The backup model is the mock. A second real provider would be better.
4. The call connection has no login, and the login limit resets on restart.
5. The instructions to the model can still be ignored by it.
6. If the connection is slow, the AI's voice can have gaps between sentences.
