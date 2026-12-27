# Phase 1 voice loop: discussion notes

Short notes of what we discussed and decided. Details, tests and status of each fix: [phase-1-voice-followups.md](../improvements/phase-1-voice-followups.md).

## The flow in one line

Mic → VAD (is someone talking?) → STT (words) → LLM (reply) → TTS (voice) → browser speaker.

## Two separate connections

| Connection | Between | Lives for |
|---|---|---|
| User WebSocket | Browser and our backend | The whole call |
| Deepgram WebSocket | Our backend and Deepgram | Opens when the user first speaks |

The browser never talks to Deepgram.

## Why Deepgram?

- It is the "ears": it turns the user's voice into text, because the LLM works on text.
- We need **streaming** STT: words must arrive while the user is still speaking, for low delay, live captions and word-based interruptions.
- The architecture doc picked it, but the reason was never written down and we have not benchmarked alternatives.
- It is optional. The default is mock STT, and Deepgram is used only with `STT_PROVIDER=deepgram` and an API key. It can also be used for TTS.
- It is replaceable: another provider only needs a new `StreamingSTT` class in `backend/app/voice/stt_base.py`.
- Trade-offs: it costs money, needs internet, and sends the user's voice to another company.

## What we learned

- **"Sent" is not "played".** TTS makes audio faster than real time, so the AI counts as speaking until the browser finishes playing.
- **VAD needs 200ms to be sure.** That audio is kept in a small buffer (pre-roll), so the first word is not lost.
- **Loudness is not speech.** A fan and a voice can be equally loud. Words are better proof.
- **The wait a user feels** is TTFA plus the 600ms of silence that ends their turn.

## Compared with Bolna (source read, not run)

- Same ideas as ours: tracking playback, and measuring the wait from when the user stopped talking.
- Bolna streams the mic to STT all the time and decides interruptions from words.
- We took the word rule and added a pause first, so the user does not wait for the words.

## Decisions

| Decision | Why |
|---|---|
| Voice pauses the AI, words stop it | "yeah" and noise should not cut the AI off |
| Pause for up to 1300ms | Real Deepgram words came 0.6-1.1s after the pause |
| No Silero VAD for now | It adds a dependency; try words and an adaptive threshold first |
| Mock STT keeps the loudness rule | It invents words for any sound |

## Problem (fixed): Deepgram closes when it hears nothing

Deepgram closes its connection after about 10 seconds without audio or a `KeepAlive` message.

1. We send it audio only while the user speaks.
2. The AI talks, or the user thinks, for more than about 10 seconds. Deepgram gets nothing and closes.
3. The user speaks. Our backend writes to the closed connection and gets an error.
4. Nothing handles that error, so the **user WebSocket closes too** and the call drops.

It is the gap since the last audio that counts, not only the length of the AI's answer.

**Reproduced** with a fake Deepgram server that closes after 1 second of silence. Not tested with the real service.

**Fix, in two parts:**

1. **KeepAlive** prevents the drop: `{"type": "KeepAlive"}` is sent after 4 idle seconds.
2. **Reconnect** repairs a drop from a network or server problem. The audio without a transcript is sent again, so the sentence is not lost.

If Deepgram cannot be reached at all, the call stays open and the user is asked to type.

Sending mic audio all the time would also keep it open, but silence is then billed as audio. It is still an option for the noise problem.

## First test with the real Deepgram service

- Working: nods, "wait", 18 seconds of silence, and a dropped line.
- The test found a bug the fake server hid: the last words of answers were cut, because we asked for the final text too early. Fixed: 32 of 32 runs were complete.
- "Redis" was often misheard. Fixed with key terms, see below.
- The first sound of a reply takes about a second. This is slower than our target.
- The API key is only in `backend/.env`, which git ignores. Tests are pinned to mock providers, so they never spend money.

## Why the last word was cut, in plain English

Think of Deepgram as a person typing what you say. They are always a little behind you.

1. You say "...in our payment service" and stop.
2. After 600ms of silence we decide you are done, and tell Deepgram: "give me the final text now" (`Finalize`).
3. Deepgram is still up to a second behind. It has only heard up to "...payment ser".
4. It must answer now, so it closes the text there. Half a word is not a word, so it writes "...in our payment".
5. The other half ("vice") arrives as a separate piece. It makes no sense alone, so it becomes empty text.

The word is lost because we cut the audio in the middle of it, not because Deepgram misheard it.

There was a second mistake: we waited only 80ms for the answer, so sometimes even finished words arrived too late.

**Fix:** let Deepgram catch up. It notices your silence and finishes the text by itself. We ask only if it has not finished after 500ms.

**Price:** the AI starts answering about 0.6s later.

**Lesson:** the fake server answered instantly, so it could never show this bug. Test timing with the real service.

## Open

- [x] Misheard technical words (item 8), except "gRPC" and "Nginx"
- [x] Half an answer lost when Deepgram stalls (item 10)
- [x] A pause to think ends the turn (item 11), if the text stops on a word like "for" or "and"
- [x] Quiet or uneven speech was not noticed (item 3), except very quiet voices
- [ ] Slow first audio (item 9)
- [x] Deepgram idle disconnect (item 6)
- [ ] Rest of the noise problem (item 3)
- [ ] Hindi/Hinglish words such as "haan" and "ruko" in the interruption word list
- [ ] One real call with a mic and live providers, with headphones and with speakers

## Key terms: helping Deepgram hear "Redis"

- Before the interview we give Deepgram a list of words to expect, taken from the resume and job description.
- Live test: technical words right went from 34 to 41 of 48. "Redis" went from 1 to 4 of 4.
- The model change alone (nova-2 to nova-3) did not help. The list did.
- A shorter list worked slightly better than a list of 50.
- Only words from our own list of technical terms are sent, so no personal details from the resume.
- Cost: about $0.183 for 30 minutes of audio, instead of $0.175. nova-3 is on a promotional price.

## How we know the user has finished, in plain English

Two different questions, answered by two different parties:

| Question | Who answers | How |
|---|---|---|
| Has the user stopped talking? | Our code | 0.6 seconds of silence |
| Is this piece of text settled? | Deepgram | `is_final: true` |

**Has the user stopped?** The mic gives us small pieces of audio, 0.02 seconds each. We measure how loud each piece is. After 30 quiet pieces in a row (30 × 0.02 = 0.6 seconds) we say the user is done. The words do not matter here.

**What does `is_final` mean?** Deepgram guesses while it listens, and corrects its guess as more words come. `is_final` means "I will not change this text any more". It does **not** mean "the user has finished". Deepgram settles a piece of text when it hears a pause, when it has enough audio, or when we ask with `Finalize`.

## How we know the whole text has arrived

We compare **seconds of audio**, not words.

1. We send the voice while it is being recorded, and add up the length of every piece we send.
2. Deepgram says which part of the audio each text covers: "final up to 2.8 seconds".
3. We subtract.

| We sent | Final text up to | Difference | Meaning |
|---|---|---|---|
| 3.1s | 1.0s | 2.1s | Words are missing, wait |
| 3.1s | 2.8s | 0.3s | Complete, send it to the LLM |

**Rule: a difference of 0.6 seconds or less means complete.** The turn ended because of 0.6 seconds of silence, so the last 0.6 seconds hold no words.

This is audio time, not clock time. If Deepgram's message comes 5 seconds late, it still says "up to 2.8 seconds", so the rule still works.

**It does not tell us if the words are right.** If Deepgram writes "release" for "Redis", the text still counts as complete.

## Why we wait up to 6 seconds, not 2

Sometimes Deepgram gets stuck for about 5 seconds. We gave up after 2, so the LLM got half an answer:

- **Before:** "I used Redis for"
- **Now:** "I used Redis for caching in our payment service"

Six seconds is the **maximum**. We continue when the text is complete or when 6 seconds have passed, whichever comes first. It is like saying "I will wait at most 30 minutes for the pizza": if it comes after 10, you eat after 10.

| Full text arrives after | We send it to the LLM after |
|---|---|
| 0.7s (normal) | 0.7s |
| 4.5s (stuck) | 4.5s, complete |
| Never | 6s, with the words we have |

After 2 seconds the screen shows "Still listening…", so the user does not think the app is frozen.

**We do not know why it gets stuck.** It could be our internet, the route, Deepgram's servers or the model. From outside they all look the same: the message comes late.

## A pause to think

**The problem:** you say "I used Redis for", think for a second and then say "caching". After 0.6 seconds we decided you were done, so the AI started to answer and "caching" became a second answer.

**The fix:** we look at the last word.

| You said | Looks | We wait for |
|---|---|---|
| "I used Redis **for**" | Unfinished | 2 seconds of silence |
| "I used Redis for caching." | Finished | 0.6 seconds, as before |

If you carry on in time, both parts become one answer. If not, the AI gets what you said.

**What it cannot do:** "I used Redis" and then a pause looks finished, so the AI will still jump in.

This is a different wait from the 6 seconds above. That one is for Deepgram to finish typing. This one is for you to finish thinking.

## The first full run in a browser

A complete interview worked in Chrome with live Deepgram, synthetic speech and a mock LLM.

**The most important bug it found (fixed):** the start of an answer could disappear, even at normal volume. We called it speech only after 0.2 seconds of loud sound **in a row**. Real speech has small gaps between syllables, and each gap restarts the count. In one test it took 1.5 seconds, and we keep only the last 0.3, so "I would use a token bucket" was lost.

**Fix:** look at the last 0.3 seconds and ask "was about half of it loud?". Small gaps no longer matter. We also keep the last full second instead of 0.3, so nothing from the start is lost.

**Price:** fast typing next to the mic can look like speech. It has no words, so no answer is sent.
