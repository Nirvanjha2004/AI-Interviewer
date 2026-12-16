# Voice Mock Interviewer + Automated Agent Eval Harness

A real-time Voice AI mock interviewer built in 5 progressive phases—from a low-latency WebSocket voice loop with barge-in interruption, to multi-agent orchestration, production LLM plumbing, cross-session memory, and an automated 20–50 persona CI eval harness.

![System Architecture](./docs/architecture.png)

## Architecture & Phased Plans (Plain English)
- **System Architecture & Glossary:** [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md)
- **Editable Excalidraw Canvas:** [docs/architecture.excalidraw](./docs/architecture.excalidraw)
- **Master 5-Phase Roadmap:** [docs/phases/README.md](./docs/phases/README.md)
  1. [Phase 1 — Live Voice Loop + Barge-In](./docs/phases/phase-1-voice-loop/plan.md) *(Completed via TDD)*
  2. [Phase 2 — Multi-Agent Interview Brain](./docs/phases/phase-2-multi-agent-brain/plan.md) *(Completed via TDD)*
  3. [Phase 3 — LLM Plumbing Gateway](./docs/phases/phase-3-llm-plumbing/plan.md) *(Completed via TDD)*
  4. [Phase 4 — Long-Term Candidate Memory](./docs/phases/phase-4-long-term-memory/plan.md)
  5. [Phase 5 — Automated CI Eval Harness](./docs/phases/phase-5-eval-harness/plan.md)

## Quick Start (Phase 1 — Works Offline With Zero API Keys!)

### 1. Run Backend (`FastAPI` + WebSocket)
```powershell
cd backend
uv sync --extra dev
uv run pytest -v
uv run uvicorn app.main:app --reload --port 8000
```
*(Copy `backend/.env.example` to `backend/.env` when you want to switch from `mock` mode to Deepgram / OpenAI / Groq / Gemini.)*

### 2. Run Frontend (`React` + `Vite` Voice Room)
```powershell
cd frontend
npm install
npm test
npm run dev
```
Open `http://localhost:3000`, click **Start Call**, speak into your mic, and interrupt the AI mid-sentence to test live **Barge-In** and **TTFA** tracking!
