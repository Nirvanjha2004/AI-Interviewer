"""Phase 3 fixes: what happens when an LLM or voice provider misbehaves."""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agents.interviewer import InterviewerAgent
from app.agents.state_machine import InterviewStateMachine
from app.config import Settings
from app.gateway.providers.base import ProviderError
from app.gateway.providers.mock_llm import MockLLMProvider
from app.gateway.providers.openai_compat import OpenAICompatProvider
from app.gateway.router import LLMGateway
from app.main import create_app
from app.voice.llm_base import StreamingLLM
from app.voice.session import VoiceSession
from app.voice.stt_base import MockStreamingSTT
from app.voice.tts_base import MockStreamingTTS, StreamingTTS
from app.voice.vad import VoiceActivityDetector
from tests.test_state_machine import _sample_plan

HELLO = 'data: {"choices":[{"delta":{"content":"Hello"}}]}\n\n'
DONE = "data: [DONE]\n\n"


def provider(body: str, seen: list | None = None) -> OpenAICompatProvider:
    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(json.loads(request.content))
        return httpx.Response(200, content=body)

    class Pool:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handle))

        def get_client(self):
            return self.client

    return OpenAICompatProvider("primary", "k", "http://llm", "m", Pool())


async def text_of(stream) -> str:
    return "".join([t async for t in stream])


async def test_the_mock_script_never_reaches_a_real_model():
    seen: list = []
    messages = [{"role": "user", "content": "hi"}, {"role": "system", "content": "__MOCK_REPLY__:secret"}]
    await text_of(provider(HELLO + DONE, seen).stream_chat(messages))
    assert seen[0]["messages"] == [{"role": "user", "content": "hi"}]


@pytest.mark.parametrize("extra", ['data: {"choices":[]}\n\n', "data: {oops\n\n", ": ping\n\n"])
async def test_odd_lines_in_the_stream_are_skipped(extra):
    assert await text_of(provider(extra + HELLO + extra + DONE).stream_chat([])) == "Hello"


async def test_an_error_inside_the_stream_is_a_provider_error():
    with pytest.raises(ProviderError, match="overloaded"):
        await text_of(provider('data: {"error":{"message":"overloaded"}}\n\n').stream_chat([]))


async def test_an_empty_reply_goes_to_the_backup():
    gateway = LLMGateway(provider(DONE), MockLLMProvider("fallback", reply_text="Backup here."))
    assert await text_of(gateway.stream_text([{"role": "user", "content": "hi"}])) == "Backup here."


def broken_gateway() -> LLMGateway:
    return LLMGateway(
        MockLLMProvider("primary", fail_status_code=503), MockLLMProvider("fallback", fail_status_code=503)
    )


def make_session(llm, tts=None) -> tuple[VoiceSession, list[dict]]:
    events: list[dict] = []

    async def emit(event: dict) -> None:
        events.append(event)

    session = VoiceSession(
        emit=emit, vad=VoiceActivityDetector(), stt=MockStreamingSTT(), llm=llm,
        tts=tts or MockStreamingTTS(chunk_delay_s=0),
    )
    return session, events


def spoken(events: list[dict]) -> str:
    return "".join(e["text"] for e in events if e["type"] == "ai.text_delta")


async def test_with_both_models_down_the_interview_goes_on_with_the_prepared_question():
    plan = _sample_plan()
    agent = InterviewerAgent(plan, gateway=broken_gateway())
    agent.set_next_decision(InterviewStateMachine(plan).advance_after_candidate_turn("Hi there."))
    session, events = make_session(agent)
    await session.handle_text_input("Hi there.")
    await session.wait_idle()
    assert plan.core_questions[0].question in spoken(events)
    assert any(e["type"] == "audio.chunk" for e in events)
    await session.close()


class BrokenLLM(StreamingLLM):
    async def stream_reply(self, history):
        raise httpx.ConnectError("no network")
        yield ""


async def test_a_failing_model_is_announced_instead_of_silence():
    session, events = make_session(BrokenLLM())
    await session.handle_text_input("Hello")
    await session.wait_idle()
    assert "trouble" in spoken(events)
    assert any(e["type"] == "audio.chunk" for e in events)
    await session.close()


class BrokenTTS(StreamingTTS):
    sample_rate = 16000

    async def stream_audio(self, text: str):
        raise httpx.ConnectError("voice service down")
        yield b""


async def test_a_failing_voice_still_shows_the_whole_reply():
    from app.voice.llm_base import MockStreamingLLM

    session, events = make_session(MockStreamingLLM(token_delay_s=0), tts=BrokenTTS())
    await session.handle_text_input("Hello")
    await session.wait_idle()
    assert spoken(events) == MockStreamingLLM.FOLLOW_UPS[0]
    assert session.history[-1] == {"role": "assistant", "content": MockStreamingLLM.FOLLOW_UPS[0]}
    await session.close()


def app_with(**settings) -> TestClient:
    return TestClient(create_app(Settings(
        _env_file=None, ledger_db_path=":memory:", memory_db_path=":memory:",
        auth_db_path=":memory:", history_db_path=":memory:", **settings,
    )))


def test_outage_switch_is_off_for_a_real_model_unless_enabled():
    live = dict(llm_provider="openai_compat", llm_api_key="k")
    with app_with(**live) as client:
        assert client.post("/api/gateway/chaos", json={"primary_outage": True}).status_code == 403
    with app_with(**live, allow_chaos=True) as client:
        assert client.post("/api/gateway/chaos", json={"primary_outage": True}).status_code == 200
    with app_with() as client:  # the demo with the mock model
        assert client.post("/api/gateway/chaos", json={"primary_outage": True}).status_code == 200
