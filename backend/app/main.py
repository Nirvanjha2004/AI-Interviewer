from __future__ import annotations

import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager
from typing import Callable, Dict, List, Optional, Sequence

import re

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator

from app.agents.interviewer import InterviewerAgent
from app.auth.clerk import ClerkAuth, looks_like_jwt
from app.auth.store import AuthError, AuthStore, User, normalize_email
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
from app.voice.key_terms import with_common_terms
from app.gateway.router import LLMGateway
from app.history.store import HistoryStore
from app.plans.store import PlanStore
from app.memory.reconciler import LLMMemoryJudge
from app.memory.schemas import MemoryAuditEntry, MemoryOp, MemoryStatus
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


MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_TYPED_ANSWER_CHARS = 5000


class LoginLimiter:
    """After 5 wrong passwords, an account waits 15 minutes. Kept in memory, per server."""

    def __init__(self, attempts: int = 5, window_s: float = 900, clock: Callable[[], float] = time.monotonic) -> None:
        self.attempts, self.window_s, self._clock = attempts, window_s, clock
        self._failures: Dict[str, List[float]] = {}

    def _recent(self, key: str) -> List[float]:
        cutoff = self._clock() - self.window_s
        recent = [t for t in self._failures.pop(key, []) if t > cutoff]
        if recent:
            self._failures[key] = recent
        return recent

    def blocked(self, key: str) -> bool:
        return len(self._recent(key)) >= self.attempts

    def failed(self, key: str) -> None:
        self._failures[key] = [*self._recent(key), self._clock()]

    def succeeded(self, key: str) -> None:
        self._failures.pop(key, None)


class ChaosConfigRequest(BaseModel):
    primary_outage: bool


_WHITESPACE_RE = re.compile(r"\s+")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_user_text(value: Optional[str]) -> Optional[str]:
    """Single line, no control characters. Edited topics end up in the interviewer prompt."""
    if value is None:
        return None
    return _WHITESPACE_RE.sub(" ", _CONTROL_RE.sub("", value)).strip()


class MemoryEditRequest(BaseModel):
    topic: Optional[str] = Field(default=None, max_length=80)
    summary: Optional[str] = Field(default=None, max_length=500)
    latest_score: Optional[float] = Field(default=None, ge=0, le=5)
    # Dragging a note to "Mastered" (resolved) or back onto the list (active).
    status: Optional[MemoryStatus] = None

    @field_validator("topic", "summary")
    @classmethod
    def _clean(cls, value: Optional[str]) -> Optional[str]:
        cleaned = clean_user_text(value)
        if cleaned == "":
            raise ValueError("must not be empty")
        return cleaned


class PlanQuestionsRequest(BaseModel):
    """The prep sheet's core questions, as indexes into its current list: new order, some left out."""

    question_order: List[int] = Field(min_length=1, max_length=20)

    @field_validator("question_order")
    @classmethod
    def _unique(cls, value: List[int]) -> List[int]:
        if len(set(value)) != len(value):
            raise ValueError("each question may appear only once")
        return value


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


def _extract_mock_reply(messages: List[Dict[str, str]]) -> str:
    for msg in reversed(messages):
        content = msg.get("content", "")
        if content.startswith("__MOCK_REPLY__:"):
            return content[len("__MOCK_REPLY__:") :].strip()
    return "Good point. Can you walk me through the trade-offs you measured in production?"


def build_stt(cfg: Settings, key_terms: Sequence[str] = ()) -> StreamingSTT:
    if cfg.stt_provider == "deepgram" and cfg.deepgram_api_key:
        return DeepgramStreamingSTT(
            api_key=cfg.deepgram_api_key, sample_rate=cfg.sample_rate,
            key_terms=with_common_terms(key_terms),
        )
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

    return LLMGateway(
        primary=primary, fallback=fallback, ledger=ledger,
        voice_first_token_timeout_s=cfg.llm_voice_first_token_timeout_s,
    )


def create_app(cfg: Settings = settings, clerk: Optional[ClerkAuth] = None) -> FastAPI:
    pool = HttpClientPool()
    ledger = CostLedger(db_path=cfg.ledger_db_path)
    gateway = build_gateway(cfg, pool=pool, ledger=ledger)
    memory_store = MemoryStore(db_path=cfg.memory_db_path)
    history_store = HistoryStore(db_path=cfg.history_db_path)
    plan_store = PlanStore(db_path=cfg.plans_db_path)
    auth_store = AuthStore(db_path=cfg.auth_db_path, session_ttl_s=cfg.auth_session_ttl_days * 86400)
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
        auth_store.close()
        history_store.close()
        plan_store.close()

    application = FastAPI(
        title="Voice Mock Interviewer — Phase 4 Long-Term Memory",
        lifespan=lifespan,
    )
    # FRONTEND_ORIGIN may list several sites, comma-separated (e.g. a custom domain and the vercel.app one)
    allowed_origins = [
        o.strip().rstrip("/") for o in cfg.frontend_origin.split(",") if o.strip()
    ] + ["http://127.0.0.1:3000"]
    login_limiter = LoginLimiter()
    if clerk is None and cfg.clerk_secret_key:
        clerk = ClerkAuth(cfg.clerk_secret_key, authorized_parties=allowed_origins)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.state.memory_store = memory_store
    application.state.auth_store = auth_store
    application.state.history_store = history_store

    # ── Accounts ────────────────────────────────────────────────────────────

    def _bearer(authorization: Optional[str]) -> str:
        if authorization and authorization.lower().startswith("bearer "):
            return authorization[7:].strip()
        return ""

    def _clerk_user(token: str) -> Optional[User]:
        assert clerk is not None
        clerk_id = clerk.verify(token)
        if clerk_id is None:
            return None
        user = auth_store.user_for_clerk(clerk_id)
        if user is not None:
            return user
        # First visit: ask Clerk for the email once, then remember the link.
        info = clerk.user_info(clerk_id)
        if info is None:
            return None
        try:
            return auth_store.link_clerk_user(clerk_id, info.email, info.verified)
        except AuthError as exc:
            logging.getLogger(__name__).info("Clerk user %s not linked: %s", clerk_id, exc)
            return None

    # A plain `def`, so FastAPI runs it in a worker thread: the Clerk calls never block live audio.
    def optional_user(authorization: Optional[str] = Header(default=None)) -> Optional[User]:
        token = _bearer(authorization)
        if clerk is not None and looks_like_jwt(token):
            return _clerk_user(token)
        return auth_store.user_for_token(token)

    def password_login_allowed() -> None:
        if clerk is not None:
            raise HTTPException(status_code=410, detail="Password login is turned off. Please use Log in.")

    def current_user(user: Optional[User] = Depends(optional_user)) -> User:
        if user is None:
            raise HTTPException(status_code=401, detail="Please log in.")
        return user

    def _session_response(user: User) -> dict:
        return {"token": auth_store.create_session(user.id), "user": user.model_dump()}

    @application.post("/api/auth/signup", dependencies=[Depends(password_login_allowed)])
    async def signup(body: Credentials) -> dict:
        try:
            user = await asyncio.to_thread(auth_store.create_user, body.email, body.password)
        except AuthError as exc:
            raise HTTPException(status_code=409 if exc.code == "taken" else 400, detail=str(exc)) from exc
        return _session_response(user)

    @application.post("/api/auth/login", dependencies=[Depends(password_login_allowed)])
    async def login(body: Credentials) -> dict:
        account = normalize_email(body.email)
        if login_limiter.blocked(account):
            raise HTTPException(status_code=429, detail="Too many attempts. Try again in 15 minutes.")
        # Password hashing is slow on purpose, so keep it off the loop that carries live audio.
        user = await asyncio.to_thread(auth_store.authenticate, body.email, body.password)
        if user is None:
            login_limiter.failed(account)
            raise HTTPException(status_code=401, detail="Wrong email or password.")
        login_limiter.succeeded(account)
        return _session_response(user)

    @application.post("/api/auth/logout")
    async def logout(authorization: Optional[str] = Header(default=None)) -> dict:
        auth_store.revoke(_bearer(authorization))
        return {"ok": True}

    @application.get("/api/auth/me")
    async def me(user: User = Depends(current_user)) -> dict:
        return user.model_dump()
    chaos_state = {"primary_outage": False}

    @application.get("/health")
    async def health() -> dict:
        return {
            "status": "ok",
            "auth": "clerk" if clerk is not None else "password",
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
        if not (cfg.allow_chaos or isinstance(gateway.primary, MockLLMProvider)):
            raise HTTPException(status_code=403, detail="Outage simulation is turned off.")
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
        user: Optional[User] = Depends(optional_user),
    ) -> dict:
        """Upload Resume (PDF/TXT) or paste Resume text + JD -> returns compact Interview Prep Sheet."""
        cleaned_jd = normalize_text(jd_text)
        if not cleaned_jd:
            raise HTTPException(status_code=400, detail="Job Description text is required.")

        cleaned_resume = ""
        if resume_file is not None:
            raw_bytes = await resume_file.read(MAX_UPLOAD_BYTES + 1)
            if len(raw_bytes) > MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="The resume file must be under 5 MB.")
            try:
                cleaned_resume = extract_document_text(
                    raw_bytes, filename=resume_file.filename or "resume.txt"
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        elif resume_text:
            cleaned_resume = normalize_text(resume_text)

        if not cleaned_resume and resume_file is not None:
            raise HTTPException(
                status_code=400,
                detail="We found no text in that file (is it a scan?). Please paste your resume instead.",
            )
        if not cleaned_resume:
            raise HTTPException(
                status_code=400, detail="Please upload a Resume file or paste Resume text."
            )

        plan = build_interview_plan(resume_text=cleaned_resume, jd_text=cleaned_jd)
        # The owner comes from the login session, never from the form. Guests get no notebook.
        plan = plan.model_copy(update={"user_id": user.id if user else ""})
        # Phase 4: weave the returning candidate's weak areas into this plan
        plan = memory.personalize_plan(plan)
        plan_store.save(plan)
        return plan.model_dump()

    def _visible_plan(plan_id: str, user: Optional[User]):
        plan = plan_store.get(plan_id)
        # Someone else's plan gets the same 404 as a missing one, so its existence does not leak.
        if plan is None or (plan.user_id and (user is None or user.id != plan.user_id)):
            raise HTTPException(status_code=404, detail="This prep sheet has expired. Please make a new one.")
        return plan

    @application.get("/api/sessions/{plan_id}")
    async def get_plan(plan_id: str, user: Optional[User] = Depends(optional_user)) -> dict:
        """The interview page reloads its prep sheet by id (after a refresh or a restart)."""
        return _visible_plan(plan_id, user).model_dump()

    @application.patch("/api/sessions/{plan_id}/questions")
    async def reorder_plan_questions(
        plan_id: str, body: PlanQuestionsRequest, user: Optional[User] = Depends(optional_user)
    ) -> dict:
        """The candidate drags the core questions into the order they want, or removes some."""
        plan = _visible_plan(plan_id, user)
        if any(i < 0 or i >= len(plan.core_questions) for i in body.question_order):
            raise HTTPException(status_code=400, detail="That question is not on this prep sheet.")
        plan = plan.model_copy(update={"core_questions": [plan.core_questions[i] for i in body.question_order]})
        plan_store.save(plan)
        return plan.model_dump()

    # ── Phase 4: Coaching Notebook (transparency & control) ─────────────────

    def _notebook(user_id: str) -> dict:
        return {
            "memories": [m.model_dump(mode="json") for m in memory_store.list_memories(user_id)],
            "audit": [a.model_dump(mode="json") for a in memory_store.get_audit_log(user_id)],
        }

    @application.get("/api/memory")
    async def list_memory(user: User = Depends(current_user)) -> dict:
        return _notebook(user.id)

    @application.get("/api/memory/export")
    async def export_memory(user: User = Depends(current_user)) -> JSONResponse:
        payload = {
            "user": user.model_dump(),
            **_notebook(user.id),
            "interviews": [
                rec.model_dump(mode="json")
                for s in history_store.list_for_user(user.id, limit=1000)
                if (rec := history_store.get(user.id, s.session_id)) is not None
            ],
        }
        return JSONResponse(
            payload,
            headers={"Content-Disposition": 'attachment; filename="callback-notebook.json"'},
        )

    @application.delete("/api/memory")
    async def delete_all_memory(user: User = Depends(current_user)) -> dict:
        history_store.delete_all_for_user(user.id)
        return {"deleted": memory_store.delete_all_for_user(user.id)}

    # ── Batch 3: interview history ─────────────────────────────────────────

    @application.get("/api/interviews")
    async def list_interviews(user: User = Depends(current_user)) -> dict:
        return {"interviews": [s.model_dump() for s in history_store.list_for_user(user.id)]}

    @application.get("/api/interviews/{session_id}")
    async def get_interview(session_id: str, user: User = Depends(current_user)) -> dict:
        record = history_store.get(user.id, session_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Interview not found.")
        return record.model_dump(mode="json")

    @application.delete("/api/interviews/{session_id}")
    async def delete_interview(session_id: str, user: User = Depends(current_user)) -> dict:
        if not history_store.delete(user.id, session_id):
            raise HTTPException(status_code=404, detail="Interview not found.")
        return {"deleted": session_id}

    def _owned_memory(memory_id: str, user_id: str):
        item = memory_store.get(memory_id)
        if item is None or item.user_id != user_id:
            raise HTTPException(status_code=404, detail="Memory not found.")
        return item

    @application.patch("/api/memory/{memory_id}")
    async def edit_memory(
        memory_id: str, body: MemoryEditRequest, user: User = Depends(current_user)
    ) -> dict:
        user_id = user.id
        item = _owned_memory(memory_id, user_id)
        updated = memory_store.update(
            memory_id, topic=body.topic, summary=body.summary, latest_score=body.latest_score,
            status=body.status,
        )
        moved = body.status is not None and body.status != item.status
        if moved and body.status == MemoryStatus.RESOLVED:
            message = f'You marked "{item.topic}" as mastered.'
        elif moved:
            message = f'You put "{item.topic}" back on your list.'
        else:
            message = f'You edited "{item.topic}".'
        memory_store.log_audit(
            MemoryAuditEntry(
                user_id=user_id, session_id="manual", op=MemoryOp.UPDATE, memory_id=memory_id,
                topic=updated.topic if updated else item.topic, reason="Edited manually by user.",
                before_score=item.latest_score, after_score=updated.latest_score if updated else None,
                message=message,
            )
        )
        return updated.model_dump(mode="json") if updated else {}

    @application.delete("/api/memory/{memory_id}")
    async def delete_memory(memory_id: str, user: User = Depends(current_user)) -> dict:
        user_id = user.id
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
        # Browsers say which site opened the socket, and CORS does not apply to WebSockets.
        origin = websocket.headers.get("origin")
        if origin and origin not in allowed_origins:
            await websocket.close(code=1008)
            return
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

        plan = await asyncio.to_thread(plan_store.get, plan_id) if plan_id else None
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
            history_store.save(plan.user_id, session.session_id, scorecard, user_turns)
            result = await memory.ingest_session(
                plan.user_id, session.session_id, scorecard, user_turns
            )
            return [a.model_dump(mode="json") for a in result.audit]

        session = VoiceSession(
            emit=emit,
            vad=vad,
            stt=build_stt(cfg, key_terms=plan.key_terms if plan is not None else ()),
            llm=llm,
            tts=build_tts(cfg),
            state_machine=state_machine,
            scorer=scorer,
            on_wrap_up=ingest_memory if plan is not None and plan.user_id else None,
            interrupt_decision_ms=cfg.interrupt_decision_ms,
            unfinished_wait_ms=cfg.unfinished_wait_ms,
            turn_wait_ms=cfg.turn_wait_ms,
        )

        await emit(
            SessionReadyEvent(
                session_id=session.session_id, sample_rate=cfg.sample_rate
            ).model_dump()
        )

        if plan is not None:
            await session.start_opening_greeting()

        try:
            while True:
                packet = await websocket.receive()
                if packet.get("type") == "websocket.disconnect":
                    break
                if packet.get("bytes") is not None:
                    await session.handle_audio_chunk(packet["bytes"])
                elif packet.get("text") is not None:
                    try:
                        msg = parse_client_message(json.loads(packet["text"]))
                    except ValueError:  # bad JSON or an unknown message: skip it, keep the call
                        logger.warning("Ignored a malformed client message")
                        continue
                    if msg.text and len(msg.text) > MAX_TYPED_ANSWER_CHARS:
                        continue
                    if msg.type == "client.mute":
                        session.set_muted(bool(msg.muted))
                    elif msg.type == "client.playback_mark" and msg.turn_id is not None and msg.seq is not None:
                        session.handle_playback_mark(msg.turn_id, msg.seq)
                    elif msg.type == "client.finish_turn":
                        await session.finish_turn()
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
