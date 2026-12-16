# Phase 3 Plan — LLM Plumbing & Traffic Gateway ("Reliability, Speed & Cost Control")

> **Goal in One Sentence:** Build our own lightweight, Portkey-style **LLM Gateway** so every AI call in our voice app uses pre-warmed network connections, retries automatically on hiccups, fails over to a backup AI provider without dropping the voice call, and logs every token and fraction of a cent spent.

---

## 1. Plain-English Mental Model (Why Does a Voice App Need "LLM Plumbing"?)

In a normal text chatbot, if OpenAI or Gemini has a random 2-second hiccup or returns a `503 Server Busy` error, you show a spinning wheel or retry quietly. Nobody notices.

In a **live voice interview**, a 3-second stall feels like **the interviewer hung up the phone**.

Even worse, if your code creates a brand-new network connection every time the candidate finishes speaking, your server wastes **`100ms to 250ms`** just shaking hands over HTTPS/TLS before sending a single word!

So in Phase 3, instead of letting our Interviewer and Scorer agents call OpenAI/Gemini/Groq directly, **every single AI request goes through one central Traffic Controller (`LLMGateway`)** that handles four unglamorous—but mission-critical—jobs:

1. **Connection Pooling ("Keeping the Highway Lanes Warm"):**
   - Instead of opening and closing a fresh HTTPS connection on every turn, we keep a shared pool of warm `HTTP/2` connections open to our primary and backup AI providers from the moment the server boots.
   - Result: Saves **`100–250ms`** on every single turn for free.

2. **Smart Timeouts & Retries ("Voice-Aware Patience"):**
   - Standard AI SDKs wait `60 seconds` before timing out! Waiting 60 seconds in a voice call is useless.
   - For the **Live Interviewer**, if the primary LLM hasn't sent its **very first word (`TTFT` — Time To First Token)** within **`1,200ms`**, or throws a `429 Rate Limit` / `5xx Server Error`, we retry once with a tiny jittered delay (`150ms`) or jump straight to our backup provider.
   - For the **Background Scorer** (which isn't blocking live speech), we allow a gentler timeout (`4–5 seconds`) and standard exponential backoff (`0.3s` $\rightarrow$ `0.8s` $\rightarrow$ `1.6s`).

3. **Automatic Fallback Provider ("The Spare Tire"):**
   - If the Primary LLM (say, `Gemini Flash` or `GPT-4o-mini`) is down, rate-limited, or too slow twice in a row, a **Circuit Breaker** trips and automatically routes calls to our **Fallback Provider** (say, `Groq Llama` or `Anthropic Haiku` or `OpenAI`) using the exact same normalized message format.
   - The candidate on the microphone never even knows an outage happened!

4. **Token & Cost Ledger ("The Itemized Receipt"):**
   - Every streaming or JSON call automatically counts input tokens, output tokens, cached tokens, first-token latency (`TTFT`), retry count, which provider answered, and exact **USD cost** down to `$0.00001`.
   - At the end of any interview (and inside our Phase 5 CI Eval Suite!), we know to the penny how much an interview costs.

---

## 2. Folders & Files We Will Create in Phase 3

```text
AI-Interviewer/
└── backend/
    ├── app/
    │   └── gateway/
    │       ├── router.py             # Main entry point: stream_chat() & structured_json()
    │       ├── client_pool.py        # Shared persistent httpx.AsyncClient (HTTP/2 keep-alive pool)
    │       ├── providers/
    │       │   ├── base.py           # Standard plug-in contract every LLM provider follows
    │       │   ├── openai_compat.py  # Works for OpenAI, Groq, Together, DeepSeek, local Ollama/vLLM
    │       │   ├── gemini.py         # Native Google Gemini streaming + JSON adapter
    │       │   └── mock_llm.py       # Zero-cost deterministic provider for fast offline tests
    │       ├── retry_policy.py       # Voice-fast timeouts, jittered backoff & circuit breaker
    │       ├── pricing.py            # Per-1M-token price table + token counter
    │       └── cost_ledger.py        # Saves per-turn & per-session cost/latency telemetry to SQLite
    └── tests/
        └── test_gateway_failover.py  # Simulates 503/timeout on Primary -> verifies instant switch to Fallback
```

---

## 3. Step-by-Step Build Approach

### Step 1: Build the Shared Warm Connection Pool (`client_pool.py`)
- Create a single app-wide `httpx.AsyncClient(http2=True)` initialized when FastAPI starts up (`lifespan`) and closed cleanly on shutdown.
- Configure sensible pool limits (`max_connections=100`, `max_keepalive_connections=30`, `keepalive_expiry=60s`) so even when Phase 5 runs **20–50 simulated candidates in parallel**, connections are reused smoothly without socket exhaustion.
- **Bonus trick ("Pre-warming"):** When a user opens the interview setup screen, send a tiny lightweight ping/handshake so the TLS socket is already hot before they speak their first word!

### Step 2: Normalize Providers Behind One Simple Interface (`providers/`)
Different AI companies format their streaming responses slightly differently. We hide all those differences behind two clean functions in `router.py`:
1. `gateway.stream_text(messages, role="interviewer")` $\rightarrow$ yields plain text chunks as fast as possible for TTS.
2. `gateway.complete_json(messages, schema=TurnEvaluation, role="scorer")` $\rightarrow$ returns a validated Pydantic object for our Silent Scorer and Memory Extractor.

Notice the `role=` tag! Tagging every call by role (`"interviewer"`, `"scorer"`, `"memory"`, `"planner"`) lets us:
- Give `"interviewer"` ultra-strict low-latency timeouts (`1.2s` to first token) and a super-fast model.
- Give `"scorer"` and `"memory"` slightly more relaxed timeouts and a super-cheap/accurate JSON model.
- Break down our cost report by agent (*"Interviewer cost $0.012, Scorer cost $0.004"*).

### Step 3: Add Voice-Safe Streaming Failover (`retry_policy.py`)
Here is a classic subtle bug in streaming apps that we will deliberately prevent:
- **Case A — Failure *before* any words were spoken:** Primary LLM times out (`> 1.2s`) or returns `429 / 500 / 503` before yielding word #1 $\rightarrow$ **Safe to switch immediately to Fallback Provider!** The user just hears the Backup LLM answer smoothly ~1 second later.
- **Case B — Failure *mid-sentence* after 10 words were already spoken out loud:** If we blindly restarted the whole prompt on the Fallback Provider from scratch, the AI would repeat the start of its sentence twice! Instead, if a stream drops mid-sentence, we pass the *already-spoken partial text* to the fallback prompt (*"Continue seamlessly from these exact words without repeating them: ..."*) or finish the current sentence gracefully.
- **Circuit Breaker:** If Primary fails 3 times within 30 seconds, mark Primary `"cooling down"` for 60 seconds and send requests straight to Fallback immediately (skipping the `1.2s` wait altogether!).

### Step 4: Build the Token & Cost Ledger (`pricing.py` & `cost_ledger.py`)
- Capture exact usage metadata returned at the end of each stream (and keep a local `tiktoken` / character-estimator fallback if a stream is cancelled mid-sentence by user Barge-In!).
- Notice how important that is: **when a user interrupts the AI mid-sentence, we cancel the LLM stream early—and our ledger still accurately records only the tokens generated up to the moment of interruption!**
- Store every call in a lightweight local `SQLite` table (`llm_calls`: `session_id`, `turn_id`, `agent_role`, `provider`, `model`, `ttft_ms`, `total_ms`, `tokens_in`, `tokens_out`, `retries`, `fallback_used`, `cost_usd`) and stream live session cost (`$0.024`) to the UI header.

---

## 4. Tricky Edge Cases We Will Handle

1. **Barge-In Cancellation vs. Error Retries:** In Python `asyncio`, cancelling a task raises `asyncio.CancelledError`. Our retry logic must **never** treat a user Barge-In cancellation as a network failure—it stops immediately without retrying or tripping the circuit breaker!
2. **Rate-Limit `Retry-After` Headers:** If a provider sends `HTTP 429` with `Retry-After: 15`, waiting 15 seconds on a live voice call is unacceptable—so our gateway immediately jumps to the Fallback Provider instead of sleeping for 15 seconds.

---

## 5. How We Know Phase 3 Is Done (Checklist — Completed)

- [x] Run a live voice interview and inspect the **Telemetry & Cost panel** (`GatewayTelemetryBar`) showing per-turn `TTFT`, token counts, provider used, and running dollar cost.
- [x] **Chaos Test (Live Failover):** Toggle **"Simulate Primary Outage"** (`POST /api/gateway/chaos`) mid-interview $\rightarrow$ verify the **Fallback Provider** answers seamlessly without dropping the call (`test_live_mid_interview_chaos_failover_and_telemetry_events`).
- [x] Verify Barge-In mid-stream cleanly aborts the HTTP stream (stopping token billing early) without triggering false retries or tripping the circuit breaker.
- [x] Automated tests (`test_gateway_components.py`, `test_gateway_failover.py`, `test_phase3_integration.py`) verify HTTP/2 connection reuse, retry backoff, circuit-breaker cooldown, mid-sentence recovery, and accurate SQLite cost math.
