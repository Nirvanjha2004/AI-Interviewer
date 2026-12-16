from __future__ import annotations

import json
import logging
from typing import Dict, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.agents.interviewer import InterviewerAgent
from app.agents.schemas import InterviewPlan
from app.agents.scorer import ScorerAgent
from app.agents.state_machine import InterviewStateMachine
from app.config import Settings, settings
from app.documents.briefing import build_interview_plan
from app.documents.parser import extract_document_text, normalize_text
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
    application = FastAPI(title="Voice Mock Interviewer — Phase 2 Multi-Agent Brain")
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[cfg.frontend_origin, "http://127.0.0.1:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # In-memory store for pre-call Interview Prep Sheets (upgraded to SQLite in Phase 4)
    plan_store: Dict[str, InterviewPlan] = {}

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

    @application.post("/api/sessions/prepare")
    async def prepare_interview(
        jd_text: str = Form(...),
        resume_text: Optional[str] = Form(default=None),
        resume_file: Optional[UploadFile] = File(default=None),
    ) -> dict:
        """Upload Resume (PDF/TXT) or paste Resume text + JD -> returns compact Interview Prep Sheet."""
        cleaned_jd = normalize_text(jd_text)
        if not cleaned_jd:
            raise HTTPException(status_code=400, detail="Job Description text is required.")

        cleaned_resume = ""
        if resume_file is not None:
            raw_bytes = await resume_file.read()
            try:
                cleaned_resume = extract_document_text(
                    raw_bytes, filename=resume_file.filename or "resume.txt"
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        elif resume_text:
            cleaned_resume = normalize_text(resume_text)

        if not cleaned_resume:
            raise HTTPException(
                status_code=400, detail="Please upload a Resume file or paste Resume text."
            )

        plan = build_interview_plan(resume_text=cleaned_resume, jd_text=cleaned_jd)
        plan_store[plan.plan_id] = plan
        return plan.model_dump()

    @application.websocket("/ws/interview")
    async def interview_ws(
        websocket: WebSocket,
        plan_id: Optional[str] = Query(default=None),
    ) -> None:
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

        plan = plan_store.get(plan_id) if plan_id else None
        state_machine: Optional[InterviewStateMachine] = None
        scorer: Optional[ScorerAgent] = None

        if plan is not None:
            state_machine = InterviewStateMachine(plan=plan)
            scorer = ScorerAgent(plan=plan)
            api_key = cfg.llm_api_key or cfg.openai_api_key
            llm: StreamingLLM = InterviewerAgent(
                plan=plan,
                api_key=api_key,
                base_url=cfg.llm_base_url,
                model=cfg.llm_model,
                use_live_llm=(cfg.llm_provider == "openai_compat" and bool(api_key)),
            )
        else:
            llm = build_llm(cfg)

        session = VoiceSession(
            emit=emit,
            vad=vad,
            stt=build_stt(cfg),
            llm=llm,
            tts=build_tts(cfg),
            state_machine=state_machine,
            scorer=scorer,
        )

        await emit(
            SessionReadyEvent(
                session_id=session.session_id, sample_rate=cfg.sample_rate
            ).model_dump()
        )

        if plan is not None:
            await session.send_opening_greeting()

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
