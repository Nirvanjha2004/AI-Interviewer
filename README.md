<div align="center">

<img src="frontend/public/favicon.svg" width="72" alt="Callback logo">

# Callback

**Rehearse out loud. Get the callback.**

A real-time voice mock interviewer. It reads your resume and the job post, interviews you out loud (you can talk over it), grades every answer in the background, and remembers what you need to work on next time.

[![agent-evals](https://github.com/Nirvanjha2004/AI-Interviewer/actions/workflows/agent-evals.yml/badge.svg)](https://github.com/Nirvanjha2004/AI-Interviewer/actions/workflows/agent-evals.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB)
![FastAPI](https://img.shields.io/badge/FastAPI-WebSockets-009688)
![React 19](https://img.shields.io/badge/React-19-61DAFB)
![Runs offline](https://img.shields.io/badge/runs%20offline-mock%20providers-1F7A5C)

<a href="docs/media/callback-launch.mp4"><img src="docs/media/callback-teaser.gif" width="860" alt="Callback launch video: prepare, a live voice call, the debrief and the coaching notebook"></a>

<sub>A 19-second preview. Click it for the full 51-second launch video (MP4, 1080p).</sub>

</div>

## Contents

- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Tech stack](#tech-stack)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Run with Docker](#run-with-docker)
- [Project structure](#project-structure)
- [Tests, evals and CI](#tests-evals-and-ci)
- [Status and known limits](#status-and-known-limits)
- [Docs](#docs)

## What it does

| Step | What you do | What Callback does |
|---|---|---|
| **1. Prepare** | Drop in a resume (PDF, TXT, MD) and paste a job post, or press *Try a sample* | Builds a prep sheet: your skills, resume highlights, and core questions taken from your own projects, each with what a strong answer covers. Drag the questions into the order you want. |
| **2. Perform** | Answer out loud, or type if you have no mic | A live voice call. Speech-to-text streams while you talk, the interviewer answers in a voice, and you can interrupt it. Live captions, a stage tracker and a *Live coach* panel with each answer's scores. |
| **3. Review** | Read the debrief | A score out of 5, a verdict, what landed, what to work on, and every answer graded on depth, clarity and role fit, with a coach's note on weak ones. |
| **4. Come back** | Sign in (Google via Clerk, or email + password) | Your dashboard keeps every interview and a coaching notebook. Weak topics come first next time. Drag a note to *Mastered* when you've nailed it. |

Guests can practise without an account; nothing is saved for them.

## How it works

![Callback architecture: before the call, the live call, after the call and the CI quality gate](./docs/architecture.png)

<sub>Edit it: open [`docs/architecture.excalidraw`](./docs/architecture.excalidraw) in [excalidraw.com](https://excalidraw.com).</sub>

**Before the call.** `POST /api/sessions` turns the resume and job post into a prep sheet. No LLM is used, so it's fast and free. Sheets are stored in SQLite for 7 days, so a refresh keeps them.

**The live call.** One WebSocket per call carries your mic audio up and the AI's voice down.

- **Voice loop:**
  - Turn detection: 0.6 s of silence ends your turn. It waits longer if you stop on "for" or "and".
  - Streaming speech-to-text: Deepgram nova-3, primed with tech terms from your resume.
  - Streaming text-to-speech.
  - **Barge-in:** your voice pauses the AI, and real words stop it, so "yeah" and background noise don't cut it off.
- **Interview brain:**
  - A state machine of plain rules (Intro → Core question ⇄ Follow-up → Wrap-up) decides what comes next in under 1 ms. A follow-up happens only when the answer was short, vague or a trick attempt.
  - The interviewer agent writes the next line.
  - A silent scorer grades every answer in the background, so the voice never waits for it.
- **LLM gateway:** every LLM call goes through one door, which adds:
  - a 2.5 s first-word timeout, then one retry
  - a circuit breaker (3 failures and that model is skipped for 60 s)
  - a backup model
  - a cost ledger
  
  If every model is down, the interviewer reads the prep sheet's next question, so the call never goes silent.

**After the call.** The scorecard is saved to your history. A memory reconciler updates your coaching notebook (add, update, retire or ignore each topic). It retires a weak topic only with proof: 4 of 5 or better, twice. The top 3 notes go into the interviewer's prompt in your next interview.

More detail: [architecture and glossary](./docs/ARCHITECTURE.md).

## Tech stack

| Layer | Built with |
|---|---|
| Backend | Python 3.11+, FastAPI, WebSockets, httpx (HTTP/2), Pydantic, SQLite |
| Voice | Deepgram (streaming speech-to-text and text-to-speech), OpenAI text-to-speech, or mock |
| LLM | Any OpenAI-compatible API (tested with Gemini `gemini-3.5-flash-lite`), Groq as an optional backup, or mock |
| Frontend | React 19, Vite 6, React Router 7, TypeScript, dnd-kit (drag and drop), Lucide icons |
| Auth | Clerk (Google sign-in) or built-in email + password (scrypt-hashed) |
| Quality | pytest, Vitest, an eval harness with 33 simulated candidates, GitHub Actions, Docker |
| Video | Remotion (the launch video is React code, see [`video/`](./video)) |

## Quick start

Works offline with no API keys: every provider defaults to a mock.

**1. Backend** (FastAPI + WebSocket, needs [uv](https://docs.astral.sh/uv/))

```bash
cd backend
uv sync --extra dev
uv run uvicorn app.main:app --reload --port 8000
```

**2. Frontend** (React + Vite, needs Node 20+)

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000, press **Start a mock interview**, then **Try a sample**.

## Configuration

Copy `backend/.env.example` to `backend/.env` (and `frontend/.env.example` to `frontend/.env`). Both are git-ignored. The settings you're most likely to change:

| Setting | File | What it does |
|---|---|---|
| `STT_PROVIDER` / `TTS_PROVIDER` | backend | `mock` or `deepgram` (TTS also takes `openai`) |
| `DEEPGRAM_API_KEY` | backend | Needed for real speech |
| `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | backend | `openai_compat` with any OpenAI-compatible endpoint |
| `FALLBACK_LLM_*` | backend | The backup model (default: mock) |
| `LLM_VOICE_FIRST_TOKEN_TIMEOUT_S` | backend | How long a live call waits for the first word (default 2.5) |
| `CLERK_SECRET_KEY` | backend | Turns on Google sign-in. Set it together with the frontend key. |
| `VITE_CLERK_PUBLISHABLE_KEY` | frontend | The matching Clerk key; leave empty for email + password |
| `VITE_API_URL`, `VITE_WS_URL` | frontend | Backend address (defaults to `localhost:8000`) |
| `*_DB_PATH` | backend | SQLite files under `backend/data/`. Use `:memory:` for a throwaway session. |

`GET /health` shows which providers and which login are active.

## Run with Docker

```bash
docker compose up --build
```

Frontend on http://localhost:3000, backend on http://localhost:8000. Accounts, notebooks and history are kept in the `callback-data` volume (`docker compose down -v` deletes them).

**Deploying elsewhere.** The browser talks to the backend directly. So build the frontend with URLs the browser can reach, and allow that origin on the backend:

```bash
PUBLIC_API_URL=https://api.example.com PUBLIC_WS_URL=wss://api.example.com/ws/interview \
FRONTEND_ORIGIN=https://app.example.com docker compose up --build -d
```

Serve both over HTTPS, because browsers only allow the microphone on `https://` or `localhost`. Your proxy must also forward WebSocket upgrades for `/ws/interview`. SQLite is fine for one backend instance; with more than one you need a shared database.

## Project structure

```
backend/app/
  voice/        mic → turn detection → speech-to-text → text-to-speech, barge-in
  agents/       state machine, interviewer, silent scorer
  documents/    resume + job post → prep sheet
  gateway/      LLM gateway: timeout, retry, fallback, circuit breaker, cost ledger
  memory/       coaching notebook: extract, reconcile, inject
  auth/ history/ plans/   accounts, saved interviews, prep sheets (SQLite)
frontend/src/
  pages/        Home, Sign in, Prepare, Interview, Report, Dashboard, Settings
  components/   app bar, interview room, debrief, dashboard board, UI kit
evals/          33 personas, candidate simulator, judges, thresholds
docs/           architecture, phase plans, discussion notes, changes
video/          Remotion launch video + screenshot and diagram scripts
```

## Tests, evals and CI

```bash
# Backend: fast suite (~1 min) skips tests that drive full interviews
cd backend && uv run pytest -m "not slow"
# Backend: everything, as CI runs it
uv run pytest

# Frontend: typecheck, unit tests, production build
cd frontend && npx tsc -b && npm test && npm run build

# Eval harness: 33 simulated candidates on mock providers (~80 s, free)
uv run --project backend python -m evals.runner --suite ci
```

**The eval harness.** 33 simulated candidates each run a full interview against the real backend:

- strong, vague and rambling answers
- interrupting the AI
- background noise
- prompt-injection attacks

Rule-based judges check 13 limits in [`evals/thresholds.yaml`](./evals/thresholds.yaml). For example:

- every interview finishes
- the AI stops within 150 ms when interrupted
- every injection attempt is blocked
- no follow-up after a strong answer
- the grader's private note is never spoken

See [evals/README.md](./evals/README.md).

**CI** (`.github/workflows/agent-evals.yml`) runs on every push and pull request:

- backend tests and the eval gate
- frontend typecheck, tests and build
- a Docker smoke test

## Status and known limits

Callback is a working prototype. To be clear about what has and hasn't been proven:

- **The scorer counts technical words, numbers and length.** It doesn't understand the answer, so a list of buzzwords can score well. An LLM-based scorer is the next big step.
- **The eval harness checks our code, not the AI's quality.** It runs on mock providers, so it catches regressions (broken follow-ups, injection, barge-in, cost) but says nothing about a real LLM's questions. A tier-2 run with live providers is set up but hasn't been run yet.
- **Real providers have been tried, but not much:**
  - Live Deepgram: tested on its own and in a browser run with synthetic speech.
  - Gemini: a few typed interviews.
  - A full call with a person on a real microphone hasn't happened yet.
- **English only** for interruption words, ending the interview and "repeat the question".
- The interview socket doesn't yet check who owns a prep sheet.

Plain-English notes on every phase and what's still open: [docs/notes](./docs/notes/README.md). Every change: [CHANGES](./docs/CHANGES.md).

## Docs

| | |
|---|---|
| [Project overview](./docs/PROJECT-OVERVIEW.md) | Everything in one place: before/after metrics, what is proven and what is not, next steps |
| [Architecture and glossary](./docs/ARCHITECTURE.md) | How the parts fit, with the words explained |
| [Phase plans](./docs/phases/README.md) | The five build phases: voice, brain, gateway, memory, evals |
| [Discussion notes](./docs/notes/README.md) | What was broken, why, and what changed, phase by phase |
| [Follow-ups](./docs/improvements/) | Known gaps with root causes |
| [`video/`](./video) | Rebuild the launch video and the diagram |

## Credits

Fonts: Bricolage Grotesque, Inter and JetBrains Mono (Google Fonts, SIL Open Font License). Icons: [Lucide](https://lucide.dev) (ISC). Diagram drawn with [Excalidraw](https://excalidraw.com). Video made with [Remotion](https://www.remotion.dev).
