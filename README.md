# Callback

**Rehearse now. Get the callback.** Callback is a real-time voice mock interviewer: it reads your resume and the job description, interviews you out loud (you can interrupt it any time), grades every answer silently in the background, and keeps a coaching notebook of what to work on next time. An automated eval harness with 33 simulated candidates guards quality in CI.

![System Architecture](./docs/architecture.png)

## What's inside

| Phase | Status | What it adds |
| :--- | :---: | :--- |
| [1. Live voice loop](./docs/phases/phase-1-voice-loop/plan.md) | Done | Browser mic → WebSocket → VAD + live captions (STT) → AI reply → streamed voice (TTS), barge-in, TTFA timer |
| [2. Multi-agent brain](./docs/phases/phase-2-multi-agent-brain/plan.md) | Done | Resume + JD grounding, Intro → Core → Follow-up → Wrap-up state machine, live Interviewer + background Silent Scorer |
| [3. LLM gateway](./docs/phases/phase-3-llm-plumbing/plan.md) | Done | Pre-warmed HTTP/2 pool, retries, circuit breaker, backup-provider failover, token & cost ledger |
| [4. Long-term memory](./docs/phases/phase-4-long-term-memory/plan.md) | Done | Coaching notebook with ADD / UPDATE / DELETE / IGNORE reconciliation, injected into the next interview |
| [5. Eval harness](./docs/phases/phase-5-eval-harness/plan.md) | Done (Tier 2 unverified) | 33 personas (strong, vague, rambling, barge-in, noisy audio, prompt injection), judges, thresholds gate in GitHub Actions |

More: [architecture & glossary](./docs/ARCHITECTURE.md) · [roadmap](./docs/phases/README.md) · [known gaps & follow-ups](./docs/improvements/)

## Quick start (works offline, no API keys)

### 1. Backend (FastAPI + WebSocket)
```powershell
cd backend
uv sync --extra dev
uv run uvicorn app.main:app --reload --port 8000
```
Copy `backend/.env.example` to `backend/.env` to switch from `mock` providers to Deepgram / OpenAI-compatible LLMs.

Data is stored in SQLite files under `backend/data/` (`cost_ledger.db`, `memory.db`, `auth.db`, `history.db`), so accounts, the coaching notebook and your interview history survive restarts. Set `LEDGER_DB_PATH` / `MEMORY_DB_PATH` / `AUTH_DB_PATH` / `HISTORY_DB_PATH` to `:memory:` for a throwaway session.

**Accounts.** Anyone can practise as a guest. Logging in (email + password) turns on the coaching notebook: the server works out who you are from the login token, never from a `user_id` the browser sends. Passwords are hashed with scrypt; only a SHA-256 hash of each login token is stored. Logged-in users also get **My interviews**: every finished interview with its debrief. In the notebook you can export everything as JSON or delete everything (notes, audit trail and interview history).

### 2. Frontend (React + Vite)
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:3000`:
1. **Prepare:** drop in a resume and paste a job description (or press *Try a sample*) and generate the prep sheet. Drag the questions (or use the arrows) to set the order they're asked in.
2. **Perform:** press *Start interview*, allow the microphone and answer out loud. No mic? Type answers in the transcript panel. *Live coach* shows each answer's scores as you go.
3. **Review:** see your score, verdict and answer-by-answer debrief. Signed in, your dashboard keeps every interview and a coaching notebook: drag a note to *Mastered* when you've nailed it.

The frontend reads `VITE_API_URL` and `VITE_WS_URL` (defaults: `http://localhost:8000`, `ws://localhost:8000/ws/interview`).

## Run with Docker

```bash
docker compose up --build
```

Frontend on http://localhost:3000, backend on http://localhost:8000. Accounts, notebook and history are kept in the `callback-data` volume (`docker compose down -v` deletes them). For live providers, copy `backend/.env.example` to `backend/.env` and fill in keys; compose picks it up if present.

**Deploying elsewhere:** the browser talks to the backend directly, so build the frontend with URLs the browser can reach and allow that origin on the backend:

```bash
PUBLIC_API_URL=https://api.example.com PUBLIC_WS_URL=wss://api.example.com/ws/interview \
FRONTEND_ORIGIN=https://app.example.com docker compose up --build -d
```

Put both behind HTTPS (the browser only allows the microphone on `https://` or `localhost`) and make sure your proxy forwards WebSocket upgrades for `/ws/interview`. SQLite is fine for one backend instance; run more than one and you need a shared database.

`scripts/docker-smoke.sh` builds both images, starts them, signs up, prepares a plan, checks CORS and that data survives a restart. CI runs it on every push.

## Tests

```powershell
# Backend: fast suite (~5 s) skips the tests that drive full interviews
cd backend
uv run pytest -m "not slow"
# Backend: everything (~2 min), as CI runs it
uv run pytest

# Frontend
cd frontend
npx tsc -b
npm test

# Eval harness (33 simulated candidates, mock providers)
uv run --project backend python -m evals.runner --suite ci
```
See [evals/README.md](./evals/README.md) for suites, faults and thresholds.

## CI

`.github/workflows/agent-evals.yml` runs on every push and pull request:
- **tier1:** backend tests + the 33-persona eval gate on mock providers (free).
- **frontend:** typecheck, unit tests and production build.
- **tier2:** nightly or on demand with live provider secrets (`DEEPGRAM_API_KEY`, `LLM_API_KEY`).

## Credits

Fonts: Bricolage Grotesque, Inter and JetBrains Mono (Google Fonts, SIL Open Font License). Icons: [Lucide](https://lucide.dev) (ISC).
