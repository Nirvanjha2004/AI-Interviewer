from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Plain-English configuration for the Phase 1 Live Voice Loop."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Provider modes ("mock" works offline with zero API keys)
    stt_provider: str = "mock"
    tts_provider: str = "mock"
    llm_provider: str = "mock"

    # Optional API credentials (Primary LLM)
    deepgram_api_key: str = ""
    openai_api_key: str = ""
    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    # How long a live call waits for the first word before retrying, then using the fallback.
    llm_voice_first_token_timeout_s: float = 2.5

    # Phase 3 Fallback LLM & Cost Ledger
    fallback_llm_provider: str = "mock"
    fallback_llm_api_key: str = ""
    fallback_llm_base_url: str = "https://api.groq.com/openai/v1"
    fallback_llm_model: str = "llama-3.3-70b-versatile"
    # File databases by default so costs and the coaching notebook survive restarts.
    # Tests pin both to ":memory:" in tests/conftest.py.
    ledger_db_path: str = "data/cost_ledger.db"

    # Phase 4 Long-Term Memory
    memory_db_path: str = "data/memory.db"
    memory_use_llm_judge: bool = False

    # Accounts (users + login sessions)
    auth_db_path: str = "data/auth.db"
    history_db_path: str = "data/history.db"
    plans_db_path: str = "data/plans.db"
    auth_session_ttl_days: float = 30
    # Clerk login (Google). Set it and password login turns off; leave it empty to keep passwords.
    clerk_secret_key: str = ""

    # Audio & VAD settings (16kHz mono 16-bit PCM in 20ms slices)
    sample_rate: int = 16000
    # Mock TTS "speaks" in real time by default; the eval harness speeds it up for fast CI runs
    mock_tts_chunk_delay_s: float = 0.015
    chunk_ms: int = 20
    vad_energy_threshold: float = 0.02
    vad_barge_in_ms: int = 200
    vad_end_of_turn_silence_ms: int = 600
    # How long the AI stays paused while we wait for words that prove a real interruption
    interrupt_decision_ms: int = 1300
    # Total silence before the AI answers a spoken turn, so there is time to pause and think
    turn_wait_ms: int = 4000
    # The same, when the text stops mid-sentence ("I used Redis for")
    unfinished_wait_ms: int = 5000

    # The "simulate an outage" switch always works with the mock model. With a real one it must
    # be turned on here, because anyone who can reach the server can use it.
    allow_chaos: bool = False

    # CORS for local frontend dev server
    frontend_origin: str = "http://localhost:3000"


settings = Settings()
