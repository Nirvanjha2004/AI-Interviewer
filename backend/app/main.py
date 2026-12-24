from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from typing import Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.agents.interviewer import InterviewerAgent
from app.agents.schemas import InterviewPlan
from app.agents.scorer import ScorerAgent
from app.agents.state_machine import InterviewStateMachine
from app.config import Settings, settings
from app.documents.briefing import build_interview_plan
from app.documents.parser import extract_document_text, normalize_text
from app.gateway.client_pool import HttpClientPool
from app.gateway.cost_ledger import CostLedger
from app.gateway.providers.base import LLMProvider
from app.gateway.providers.mock_llm import MockLLMProvider
from app.gateway.providers.openai_compat import OpenAICompatProvider
from app.gateway.router import LLMGateway
from app.memory.reconciler import LLMMemoryJudge
from app.memory.schemas import MemoryAuditEntry, MemoryOp
from app.memory.service import MemoryService
from app.memory.store import MemoryStore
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


class ChaosConfigRequest(BaseModel):
    primary_outage: bool


class MemoryEditRequest(BaseModel):
    topic: Optional[str] = None
    summary: Optional[str] = None
    latest_score: Optional[float] = None


def _extract_mock_reply(messages: List[Dict[str, str]]) -> str:
    for msg in reversed(messages):
        content = msg.get("content", "")
        if content.startswith("__MOCK_REPLY__:"):
            return content[len("__MOCK_REPLY__:") :].strip()
    return "Good point. Can you walk me through the trade-offs you measured in production?"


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
    return MockStreamingTTS(
        sample_rate=cfg.sample_rate,
        chunk_ms=cfg.chunk_ms,
        chunk_delay_s=cfg.mock_tts_chunk_delay_s,
    )


def build_gateway(cfg: Settings, pool: HttpClientPool, ledger: CostLedger) -> LLMGateway:
    primary_key = cfg.llm_api_key or cfg.openai_api_key
    if cfg.llm_provider == "openai_compat" and primary_key:
        primary: LLMProvider = OpenAICompatProvider(
            name="primary",
            api_key=primary_key,
            base_url=cfg.llm_base_url,
            model=cfg.llm_model,
            pool=pool,
        )
    else:
        primary = MockLLMProvider(
            name="primary",
            model="mock-primary",
            reply_builder=_extract_mock_reply,
            token_delay_s=0.008,
        )

    if cfg.fallback_llm_provider == "openai_compat" and cfg.fallback_llm_api_key:
        fallback: LLMProvider = OpenAICompatProvider(
            name="fallback",
            api_key=cfg.fallback_llm_api_key,
            base_url=cfg.fallback_llm_base_url,
            model=cfg.fallback_llm_model,
            pool=pool,
        )
    else:
        fallback = MockLLMProvider(
            name="fallback",
            model="mock-fallback",
            reply_builder=_extract_mock_reply,
            token_delay_s=0.008,
        )

    return LLMGateway(primary=primary, fallback=fallback, ledger=ledger)


def create_app(cfg: Settings = settings) -> FastAPI:
    pool = HttpClientPool()
    ledger = CostLedger(db_path=cfg.ledger_db_path)
    gateway = build_gateway(cfg, pool=pool, ledger=ledger)
    memory_store = MemoryStore(db_path=cfg.memory_db_path)
    memory = MemoryService(
        memory_store,
        judge=LLMMemoryJudge(gateway) if cfg.memory_use_llm_judge else None,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        await pool.close()
        ledger.close()
        memory_store.close()

    application = FastAPI(
        title="Voice Mock Interviewer — Phase 4 Long-Term Memory",
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[cfg.frontend_origin, "http://127.0.0.1:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    plan_store: Dict[str, InterviewPlan] = {}
    chaos_state = {"primary_outage": False}

    @application.get("/health")
    async def health() -> dict:
        return {
            "status": "ok",
            "sample_rate": cfg.sample_rate,
            "providers": {
                "stt": cfg.stt_provider,
                "llm": cfg.llm_provider,
                "fallback_llm": cfg.fallback_llm_provider,
                "tts": cfg.tts_provider,
            },
            "gateway": gateway.health_snapshot(),
        }

    @application.get("/api/gateway/telemetry")
    async def gateway_telemetry(session_id: Optional[str] = Query(default=None)) -> dict:
        return {
            "summary": ledger.get_session_summary(session_id=session_id),
            "recent_calls": ledger.get_recent_calls(session_id=session_id, limit=20),
            "health": gateway.health_snapshot(),
            "chaos": chaos_state,
        }

    @application.post("/api/gateway/chaos")
    async def toggle_gateway_chaos(body: ChaosConfigRequest) -> dict:
        """Toggle a simulated Primary LLM outage to live-test Fallback failover."""
        chaos_state["primary_outage"] = body.primary_outage
        if isinstance(gateway.primary, MockLLMProvider):
            gateway.primary.set_outage(body.primary_outage, status_code=503)
        elif body.primary_outage:
            # For live cloud providers, trip circuit breaker open so traffic routes to Fallback
            for _ in range(gateway.circuit_breaker.failure_threshold):
                gateway.circuit_breaker.record_failure(gateway.primary.name)
        else:
            gateway.circuit_breaker.record_success(gateway.primary.name)
        return {"primary_outage": chaos_state["primary_outage"], "health": gateway.health_snapshot()}

    @application.post("/api/sessions/prepare")
    async def prepare_interview(
        jd_text: str = Form(...),
        resume_text: Optional[str] = Form(default=None),
        resume_file: Optional[UploadFile] = File(default=None),
        user_id: str = Form(default="local"),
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
        plan = plan.model_copy(update={"user_id": user_id.strip() or "local"})
        # Phase 4: weave the returning candidate's weak areas into this plan
        plan = memory.personalize_plan(plan)
        plan_store[plan.plan_id] = plan
        return plan.model_dump()

    # ── Phase 4: Coaching Notebook (transparency & control) ─────────────────

    @application.get("/api/memory")
    async def list_memory(user_id: str = Query(default="local")) -> dict:
        return {
            "memories": [m.model_dump(mode="json") for m in memory_store.list_memories(user_id)],
            "audit": [a.model_dump(mode="json") for a in memory_store.get_audit_log(user_id)],
        }

    def _owned_memory(memory_id: str, user_id: str):
        item = memory_store.get(memory_id)
        if item is None or item.user_id != user_id:
            raise HTTPException(status_code=404, detail="Memory not found.")
        return item

    @application.patch("/api/memory/{memory_id}")
    async def edit_memory(
        memory_id: str, body: MemoryEditRequest, user_id: str = Query(default="local")
    ) -> dict:
        item = _owned_memory(memory_id, user_id)
        updated = memory_store.update(
            memory_id, topic=body.topic, summary=body.summary, latest_score=body.latest_score
        )
        memory_store.log_audit(
            MemoryAuditEntry(
                user_id=user_id, session_id="manual", op=MemoryOp.UPDATE, memory_id=memory_id,
                topic=updated.topic if updated else item.topic, reason="Edited manually by user.",
                before_score=item.latest_score, after_score=updated.latest_score if updated else None,
                message=f'You edited "{item.topic}".',
            )
        )
        return updated.model_dump(mode="json") if updated else {}

    @application.delete("/api/memory/{memory_id}")
    async def delete_memory(memory_id: str, user_id: str = Query(default="local")) -> dict:
        item = _owned_memory(memory_id, user_id)
        memory_store.hard_delete(memory_id, user_id)
        memory_store.log_audit(
            MemoryAuditEntry(
                user_id=user_id, session_id="manual", op=MemoryOp.DELETE, memory_id=memory_id,
                topic=item.topic, reason="Deleted manually by user.",
                before_score=item.latest_score, message=f'You deleted "{item.topic}".',
            )
        )
        return {"deleted": memory_id}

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
            llm: StreamingLLM = InterviewerAgent(plan=plan, gateway=gateway)
        else:
            llm = build_llm(cfg)

        async def ingest_memory(scorecard, user_turns) -> List[dict]:
            assert plan is not None
            result = await memory.ingest_session(
                plan.user_id, session.session_id, scorecard, user_turns
            )
            return [a.model_dump(mode="json") for a in result.audit]

        session = VoiceSession(
            emit=emit,
            vad=vad,
            stt=build_stt(cfg),
            llm=llm,
            tts=build_tts(cfg),
            state_machine=state_machine,
            scorer=scorer,
            on_wrap_up=ingest_memory if plan is not None else None,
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
