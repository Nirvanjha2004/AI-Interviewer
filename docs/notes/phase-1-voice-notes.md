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

- [ ] Misheard technical words (item 8)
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

**New problem found:** sometimes Deepgram's results stop for about 5 seconds. We wait only 2, so half the answer is lost. Not fixed yet (item 10 in the follow-ups).
