from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Plain-English configuration for the Phase 1 Live Voice Loop."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Provider modes ("mock" works offline with zero API keys)
    stt_provider: str = "mock"
    tts_provider: str = "mock"
    llm_provider: str = "mock"

    # Optional API credentials
    deepgram_api_key: str = ""
    openai_api_key: str = ""
    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"

    # Audio & VAD settings (16kHz mono 16-bit PCM in 20ms slices)
    sample_rate: int = 16000
    chunk_ms: int = 20
    vad_energy_threshold: float = 0.02
    vad_barge_in_ms: int = 200
    vad_end_of_turn_silence_ms: int = 600

    # CORS for local frontend dev server
    frontend_origin: str = "http://localhost:3000"


settings = Settings()
