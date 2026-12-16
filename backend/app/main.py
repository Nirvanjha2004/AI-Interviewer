from __future__ import annotations

import json
import logging

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.config import Settings, settings
from app.voice.llm_base import MockStreamingLLM, OpenAICompatStreamingLLM, StreamingLLM
from app.voice.protocol import SessionReadyEvent, parse_client_message
from app.voice.session import VoiceSession
from app.voice.stt_base import DeepgramStreamingSTT, MockStreamingSTT, StreamingSTT
from app.voice.tts_base import (
    DeepgramAuraStreamingTTS,
    MockStreamingTTS,
    OpenAIStreamingTTS,
    StreamingTTS,
)
from app.voice.vad import VoiceActivityDetector

logger = logging.getLogger(__name__)


def build_stt(cfg: Settings) -> StreamingSTT:
    if cfg.stt_provider == "deepgram" and cfg.deepgram_api_key:
        return DeepgramStreamingSTT(api_key=cfg.deepgram_api_key, sample_rate=cfg.sample_rate)
    return MockStreamingSTT()


def build_llm(cfg: Settings) -> StreamingLLM:
    api_key = cfg.llm_api_key or cfg.openai_api_key
    if cfg.llm_provider == "openai_compat" and api_key:
        return OpenAICompatStreamingLLM(
            api_key=api_key, base_url=cfg.llm_base_url, model=cfg.llm_model
        )
    return MockStreamingLLM()


def build_tts(cfg: Settings) -> StreamingTTS:
    if cfg.tts_provider == "openai" and cfg.openai_api_key:
        return OpenAIStreamingTTS(api_key=cfg.openai_api_key)
    if cfg.tts_provider == "deepgram" and cfg.deepgram_api_key:
        return DeepgramAuraStreamingTTS(
            api_key=cfg.deepgram_api_key, sample_rate=cfg.sample_rate
        )
    return MockStreamingTTS(sample_rate=cfg.sample_rate, chunk_ms=cfg.chunk_ms)


def create_app(cfg: Settings = settings) -> FastAPI:
    application = FastAPI(title="Voice Mock Interviewer — Phase 1 Voice Loop")
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[cfg.frontend_origin, "http://127.0.0.1:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/health")
    async def health() -> dict:
        return {
            "status": "ok",
            "sample_rate": cfg.sample_rate,
            "providers": {
                "stt": cfg.stt_provider,
                "llm": cfg.llm_provider,
                "tts": cfg.tts_provider,
            },
        }

    @application.websocket("/ws/interview")
    async def interview_ws(websocket: WebSocket) -> None:
        await websocket.accept()

        async def emit(event: dict) -> None:
            await websocket.send_json(event)

        vad = VoiceActivityDetector(
            sample_rate=cfg.sample_rate,
            chunk_ms=cfg.chunk_ms,
            energy_threshold=cfg.vad_energy_threshold,
            barge_in_ms=cfg.vad_barge_in_ms,
            end_of_turn_silence_ms=cfg.vad_end_of_turn_silence_ms,
        )
        session = VoiceSession(
            emit=emit,
            vad=vad,
            stt=build_stt(cfg),
            llm=build_llm(cfg),
            tts=build_tts(cfg),
        )

        await emit(
            SessionReadyEvent(
                session_id=session.session_id, sample_rate=cfg.sample_rate
            ).model_dump()
        )

        try:
            while True:
                packet = await websocket.receive()
                if packet.get("type") == "websocket.disconnect":
                    break
                if packet.get("bytes") is not None:
                    await session.handle_audio_chunk(packet["bytes"])
                elif packet.get("text") is not None:
                    raw = json.loads(packet["text"])
                    msg = parse_client_message(raw)
                    if msg.type == "client.mute":
                        session.set_muted(bool(msg.muted))
                    elif msg.type == "client.text_input" and msg.text:
                        await session.handle_text_input(msg.text)
                    elif msg.type == "client.stop_session":
                        await session.cancel_active_response(reason="client_stop")
                        break
        except WebSocketDisconnect:
            logger.info("Client disconnected from /ws/interview")
        finally:
            await session.close()

    return application


app = create_app()
