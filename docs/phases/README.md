# Master Build Roadmap — All 5 Phases (Plain-English Index)

Welcome! This folder contains our step-by-step battle plan for building the **Voice Mock Interviewer + Automated Agent Eval Harness** from scratch.

Everything is organized so **each phase produces a working, testable upgrade**—never leaving you with half-built parts that you can't run or hear.

---

## Overview Diagram & Blueprint
- **Visual System Architecture (PNG):** [docs/architecture.png](../architecture.png)
- **Editable Excalidraw File:** [docs/architecture.excalidraw](../architecture.excalidraw)
- **System Overview & Plain-English Dictionary:** [docs/ARCHITECTURE.md](../ARCHITECTURE.md)

---

## Detailed `plan.md` for Each Phase

| Phase | Status | Detailed Plan Link | What We Build (Plain English) | Inspired By |
| :--- | :---: | :--- | :--- | :--- |
| **Phase 1** | **Done** | [phase-1-voice-loop/plan.md](./phase-1-voice-loop/plan.md) | **The Ears, Mouth & Reflexes:** Browser mic $\rightarrow$ open WebSocket phone line $\rightarrow$ Voice Detector (`VAD`) + live captions (`STT`) $\rightarrow$ AI reply $\rightarrow$ live spoken voice (`TTS`), plus **Barge-In** (interrupting the AI mid-sentence) and a live response-speed timer (`TTFA`). *(Includes Section 6 backlog of 6 Bolna-inspired hardening upgrades for a later pass.)* | `bolna-ai/bolna` |
| **Phase 2** | **Done** | [phase-2-multi-agent-brain/plan.md](./phase-2-multi-agent-brain/plan.md) | **The Fast Talker & The Silent Judge:** Upload a Resume + Job Description $\rightarrow$ follow a 4-stage schedule (`Intro` $\rightarrow$ `Core Questions` $\rightarrow$ `Follow-up` $\rightarrow$ `Wrap-up`) with a fast **Live Interviewer Agent** and a background **Silent Scorer Agent** that grades answers with **0ms voice lag**. | `rowboatlabs/rowboat` |
| **Phase 3** | **Done** | [phase-3-llm-plumbing/plan.md](./phase-3-llm-plumbing/plan.md) | **The Traffic Controller:** Central LLM Gateway with pre-warmed `HTTP/2` network connections, voice-fast timeouts & retries, automatic switchover to a **Backup AI Provider** during outages, and a down-to-the-penny **Token & Cost Ledger**. | `Portkey-AI/gateway` |
| **Phase 4** | **Done** | [phase-4-long-term-memory/plan.md](./phase-4-long-term-memory/plan.md) | **The Coaching Notebook:** Remembers your weak areas across sessions using four smart actions (**`ADD`**, **`UPDATE`**, **`DELETE`**, **`IGNORE`**) stored in a local vector+SQLite memory store, and weaves past weak areas naturally into your next practice interview. | `mem0ai/mem0` |
| **Phase 5** | **Done** (Tier 2 + CI workflow unverified) | [phase-5-eval-harness/plan.md](./phase-5-eval-harness/plan.md) | **50 Practice Actors in CI:** Automated test lab running **20–50 simulated candidate personas** (strong, vague, rambling, off-topic, barge-in, noisy cafe audio, prompt-injection attackers) to grade **Speed (`TTFA p50/p95`)**, **Relevance**, **Hallucinations**, **Safety**, and **Cost** automatically in GitHub Actions CI. | `Cekura / Hamming AI` |

---

## Why We Build in This Exact Order

1. **Phase 1 comes first** because voice timing (`20ms` audio chunks, turn-taking pauses, and instant interruption) shapes how everything else feels. Once you can talk to the app and interrupt it smoothly, the scariest part of Voice AI is already conquered!
2. **Phase 2 plugs straight into Phase 1's voice pipe**, swapping the simple Phase-1 placeholder reply with the real **State Machine + Interviewer + Silent Scorer** grounded in your Resume & JD.
3. **Phase 3 hardens all AI calls from Phase 2** (and future Phase 4/5 calls!) behind one fast, fault-tolerant Gateway with exact token and dollar tracking.
4. **Phase 4 reads Phase 2's Scorer notes** (using Phase 3's Gateway) to build long-term memory across multiple sessions.
5. **Phase 5 tests the entire assembled machine** (Phases 1 + 2 + 3 + 4 together!) with 20–50 automated personas and locks in quality with CI checks.

---

## How We Will Work Through Each Phase Together

For every phase:
1. **Review the phase's `plan.md`** and confirm any provider/API choices.
2. **Build cleanly in small, readable files**—explaining what each piece does in plain English as we go.
3. **Run both automated tests AND a quick hands-on demo** against that phase's *"How We Know Phase X Is Done"* checklist before moving on to the next phase.
