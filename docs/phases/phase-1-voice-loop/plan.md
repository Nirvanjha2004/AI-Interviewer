# Phase 1 Plan — The Live Voice Loop ("Ears, Mouth & Reflexes")

> **Goal in One Sentence:** Build a working browser-to-server voice conversation where you talk into your microphone, hear the AI answer out loud in under a second, interrupt it mid-sentence ("barge-in"), and watch a live speed meter on screen.

---

## 1. Plain-English Mental Model (How Voice AI Actually Works)

If you have built a normal text chatbot before, it works like **texting**:
1. You type a whole message and hit Send.
2. The AI thinks and sends back a whole paragraph.

If you try to build a **voice** app like texting (record whole answer $\rightarrow$ upload audio file $\rightarrow$ transcribe whole file $\rightarrow$ generate whole AI paragraph $\rightarrow$ convert whole paragraph to MP3 $\rightarrow$ download and play), the user sits in **4 to 7 seconds of awkward silence** after every sentence. It feels broken.

To make a voice conversation feel human (under **0.5 to 0.8 seconds** of pause), we use a **bucket brigade (streaming)** where every step starts working on the first few words before the previous step is even finished:

1. **The Open Phone Line (WebSocket):** Instead of opening a new request every time you speak, your browser opens one continuous two-way lane to our Python server and keeps it open for the whole interview.
2. **Tiny Slices of Sound (20ms Audio Chunks):** Every `20 milliseconds` (50 times per second), your browser slices off a tiny piece of microphone audio and slides it down the phone line.
3. **The "Is Someone Talking?" Sensor (VAD — Voice Activity Detection):** A tiny lightweight program (`Silero VAD`) checks each `20ms` slice on our server. It answers one yes/no question: *"Is a human voice in this slice, or is it just room noise/breathing?"*
4. **The Ears (Streaming STT — Speech-to-Text):** While you are still speaking sentence #1, our transcriber is already turning your sound waves into words on the fly—just like live closed-captions on TV.
5. **The Pause Detector ("Turn-Taking"):** When VAD notices you have stopped talking for roughly `500–700ms` (a natural end-of-thought pause), we package your finished sentence and hand it to the AI brain.
6. **Sentence-by-Sentence Thinking & Speaking (LLM $\rightarrow$ Streaming TTS):**
   - We do **not** wait for the AI to write a 4-sentence answer.
   - The moment the AI writes its **first short clause or sentence** (e.g., *"That makes sense."*), we immediately hand those words to **Streaming TTS (The Mouth)** so your speakers start playing audio while the AI is still writing sentence #2!
7. **Barge-In ("Polite Interruption Reflex"):**
   - What if the AI is talking too much and you jump in with *"Wait, actually I meant..."*?
   - Even while the AI is speaking, VAD is still listening to your mic.
   - The instant VAD hears **real human speech** (for at least `~200ms`, so a desk tap or cough doesn't falsely trigger it), our server shouts **"STOP!"**:
     1. Cancels the AI's current thought.
     2. Cancels the text-to-speech generator.
     3. Sends a `CLEAR_AUDIO` signal to your browser so your speaker goes quiet in under `150ms`.

---

## 2. Folders & Files We Will Create in Phase 1

We will keep the folder layout clean so every file has one obvious job:

```text
AI-Interviewer/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI server + WebSocket endpoint (/ws/interview)
│   │   ├── config.py                # API keys & simple settings (loaded from .env)
│   │   └── voice/
│   │       ├── protocol.py          # Plain-English message types sent over WebSocket
│   │       ├── session.py           # Manages 1 live call (listening, thinking, speaking, interrupted)
│   │       ├── vad.py               # Silero VAD ("Is the human talking right now?")
│   │       ├── stt_base.py          # Plug-in interface for Ears (Deepgram + Mock/Local fallback)
│   │       ├── tts_base.py          # Plug-in interface for Mouth (Cartesia/Deepgram/ElevenLabs + Local fallback)
│   │       └── latency_tracker.py   # Stopwatch measuring "Awkward Silence Time" (TTFA)
│   ├── tests/
│   │   └── test_barge_in.py         # Automated test proving interruption stops audio cleanly
│   └── pyproject.toml               # Python dependencies
└── frontend/
    ├── src/
    │   ├── app/page.tsx             # Clean interview room screen (Mic button, waveform, live captions, TTFA badge)
    │   └── lib/
    │       ├── audioCapture.ts      # Captures mic audio at 16kHz in 20ms slices
    │       ├── audioPlayer.ts       # Plays incoming AI voice smoothly + instant stop on barge-in
    │       └── wsClient.ts          # Manages the two-way WebSocket phone line
    └── package.json
```

---

## 3. Step-by-Step Build Approach

### Step 1: Define the "Walkie-Talkie Rules" (`protocol.py`)
Before touching microphones or AI, we define the exact messages allowed on our WebSocket phone line so debugging is effortless:
- **Browser $\rightarrow$ Server:**
  - Raw microphone audio bytes (`16kHz`, mono PCM)
  - `{"type": "client.start_session"}` / `{"type": "client.mute"}`
- **Server $\rightarrow$ Browser:**
  - `{"type": "vad.status", "speaking": true}` (lights up a green ring around your mic icon so you *see* the server hears you)
  - `{"type": "stt.partial", "text": "I worked on..."}` (live gray captions while you speak)
  - `{"type": "stt.final", "text": "I worked on scaling Postgres."}` (locked-in transcript)
  - `{"type": "ai.text_delta", "text": "Nice! How big..."}` (live AI captions)
  - Raw AI voice audio chunks (tagged with a `turn_id` number!)
  - `{"type": "audio.clear", "turn_id": 3}` (**the Barge-In kill switch**—tells the browser to throw away any queued audio from turn #3 immediately)
  - `{"type": "metrics.turn", "ttfa_ms": 430}` (updates the speed meter on screen)

> **Why tag every audio chunk with a `turn_id`?**
> Suppose you interrupt the AI on Turn 3, and 10 milliseconds later a leftover packet of Turn 3 audio arrives in the browser over Wi-Fi. Because the browser sees *"Turn 3 is cancelled, we are on Turn 4 now"*, it drops that stale audio packet instead of playing a weird ghost syllable!

### Step 2: Build Browser Mic Capture & Instant-Stop Speaker (`frontend/`)
- **Mic Capture (`AudioWorklet`):** Captures clean voice audio in the browser with `echoCancellation: true` and `noiseSuppression: true` turned on (crucial so your laptop mic doesn't hear your laptop speakers and think *you* interrupted yourself!).
- **Gapless Audio Player:** Incoming AI voice arrives in small chunks. If you play each chunk independently, you hear clicks and pops. We schedule each chunk smoothly back-to-back on the Web Audio clock—and give it a `stopImmediately()` button that empties the buffer in `< 10ms` when `audio.clear` arrives.

### Step 3: Wire Up VAD ("Voice Detector") & Turn-Taking (`vad.py`)
- Run **Silero VAD** locally on CPU (it is free, tiny, and takes `< 2 milliseconds` per chunk).
- Tune two everyday human thresholds (and keep them configurable):
  1. **Interruption threshold (`~200ms` of continuous speech):** Ignore a quick throat-clear or keyboard click, but trigger Barge-In if the user actually speaks words.
  2. **End-of-turn silence (`~600ms` of quiet):** Wait long enough that a quick breath mid-sentence doesn't cut the candidate off, while still replying snappily when they finish.

### Step 4: Plug In Streaming Ears (STT) & Streaming Mouth (TTS)
- Build clean **plug-in adapters** so we are never locked into one vendor:
  - **Live Mode:** e.g., Deepgram Streaming STT + Cartesia / Deepgram Aura / ElevenLabs Flash Streaming TTS.
  - **Free / Offline Dev Mode:** Browser/Local Whisper + Local Piper/Edge TTS (or mock tone/speech adapter) so you can develop and run tests without spending a penny.
- **Sentence Chunking Trick:** Stream tokens from a placeholder Phase-1 interviewer prompt and split on punctuation (`.`, `?`, `!`, `,` after 8+ words) so TTS starts speaking the very first sentence immediately.

### Step 5: Add the Stopwatch (`latency_tracker.py`)
On every single turn, record four timestamps so we never guess why something feels slow:
1. `t0`: User stopped speaking.
2. `t1`: Final transcript ready (`STT lag`).
3. `t2`: First word back from LLM (`Brain lag`).
4. `t3`: First audio byte sent to browser (`TTS lag`).
- **`TTFA` (Time To First Audio) = `t3 - t0`**, displayed live in the corner of the UI!

---

## 4. Tricky Edge Cases We Will Handle Right Away

1. **Laptop Speaker Echo (Self-Interruption):** Rely on browser WebRTC `echoCancellation: true` + slightly higher VAD confidence threshold while AI audio is actively playing.
2. **Half-Finished Interrupted Thoughts:** When you interrupt the AI after it only spoke 1 sentence out of 3, we only save **what the AI actually said out loud** into conversation history—so the AI knows you cut it off before sentence 2!
3. **Rapid Double-Interruptions:** Use Python `asyncio.Task` cancellation per `turn_id` so old background LLM/TTS tasks are always cleaned up without memory leaks.

---

## 5. How We Know Phase 1 Is Done (Checklist — Completed)

- [x] Open `http://localhost:3000`, click **Start Call**, speak into your mic, and see your live words appear on screen as you talk.
- [x] Pause after speaking and hear the AI answer out loud with a natural voice.
- [x] Start talking **while the AI is mid-sentence** and verify the AI stops talking almost instantly (`< 150ms`) and listens to your new sentence.
- [x] See a live **`TTFA` latency badge** on screen after each turn (`< 800ms` target; verified live over WebSocket).
- [x] Automated unit & integration tests (`pytest` — 19 tests + `vitest` — 3 tests) pass without needing a real microphone.

---

## 6. Deferred Voice Hardening Upgrades (Planned for a Later Phase — Inspired by `bolna-ai/bolna`)

We intentionally kept Phase 1 lean and easy to understand first. Once our core phases are built, we will upgrade the voice engine with these **6 production patterns** learned from reading Bolna's source code:

1. **4 Decoupled `asyncio.Queue` Conveyor Belts** *(ref: `bolna/agent_manager/task_manager.py:643-655`)*
   - [ ] Split `session.py` into 4 independent async worker loops connected by queues (`audio_in_queue` $\rightarrow$ `transcript_queue` $\rightarrow$ `tts_text_queue` $\rightarrow$ `audio_out_queue`) so Ears, Brain, Mouth, and Output never block one another.
2. **Central 3-Way Audio Output Gate (`SEND` / `WAIT` / `BLOCK`)** *(ref: `bolna/agent_manager/interruption_manager.py:82-110`, `task_manager.py:9430-9510`)*
   - [ ] Add a dedicated `interruption_manager.py` with valid `sequence_ids` and a `WAIT` grace window (`300–500ms`) so the AI doesn't jump in too early when a candidate pauses to think, while `BLOCK` instantly discards stale chunks from cancelled sequences.
3. **Smart Backchannel / False-Interruption Filtering** *(ref: `bolna/agent_manager/interruption_manager.py:114-149`)*
   - [ ] Ignore short verbal nods (*"uh-huh"*, *"yeah"*, *"okay"*, *"right"*) while the AI is talking; only trigger a full barge-in when the candidate speaks `>= 2–3` words or says an explicit stop phrase (*"wait"*, *"hold on"*, *"stop"*, *"actually"*).
4. **Speaker Playback `mark` / `mark_ack` Receipts ("Exact Words Heard")** *(ref: `bolna/output_handlers/default.py:118-163`, `bolna/helpers/mark_event_meta_data.py:171-237`)*
   - [ ] Tag each outgoing audio chunk with a `mark` ID that the browser acknowledges the millisecond it finishes playing out of the speakers—so when a user interrupts mid-buffer, conversation history keeps **only the exact words the user's ears actually heard**.
5. **Stage-and-Commit History + Stuck-Flag Reset Guard** *(ref: `bolna/agent_manager/task_manager.py:9099-9108`, `9457-9506`)*
   - [ ] Only commit AI replies into `history` once audio actually reaches the `SEND` path (trimmed to ACKed heard text on interrupt), and explicitly reset `is_audio_playing = False` on the `BLOCK` path so a cancelled turn can never freeze the speaking flag.
6. **Voice Quality Benchmarks Ready for Phase 5 Evals** *(ref: `bolna/agent_manager/interruption_manager.py:435-450`)*
   - [ ] Track **`barge_in_recovery_rate`** (Hamming AI benchmark: `>90%` good, `<80%` critical) and **`talk_to_listen_ratio`** per session and feed them straight into our Phase 5 Automated CI Eval Scorecard.
