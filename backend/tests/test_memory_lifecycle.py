from __future__ import annotations

import asyncio
from typing import List, Optional

import pytest

from app.agents.schemas import FinalScorecard, InterviewStage, TurnEvaluation
from app.memory.extractor import extract_observations
from app.memory.injector import build_coaching_note
from app.memory.reconciler import LLMMemoryJudge, Reconciler
from app.memory.schemas import (
    MemoryCategory,
    MemoryDecision,
    MemoryOp,
    MemoryStatus,
    Observation,
)
from app.memory.service import MemoryService
from app.memory.store import MemoryStore

USER = "alex"


def ev(topic: str, depth: int, turn_id: int = 1, clarity: int = 4, weak: Optional[str] = None,
       stage: InterviewStage = InterviewStage.CORE_QUESTIONS) -> TurnEvaluation:
    return TurnEvaluation(
        turn_id=turn_id, stage=stage, topic=topic, technical_depth=depth, clarity=clarity,
        role_alignment=depth,
        detected_weak_area=weak if weak is not None else (
            f"{topic}: lacked concrete failure-mode or metric specifics" if depth <= 3 else None
        ),
        needs_probe=depth <= 3,
    )


def card(evals: List[TurnEvaluation]) -> FinalScorecard:
    return FinalScorecard(
        role_title="Backend", candidate_name="Alex", turns_evaluated=len(evals),
        avg_technical_depth=3, avg_clarity=3, avg_role_alignment=3, overall_score=3,
        recommendation="x", turn_evaluations=evals,
    )


@pytest.fixture
def service() -> MemoryService:
    return MemoryService(MemoryStore(":memory:"))


def ops(result) -> dict:
    return {(a.topic, a.op) for a in result.audit}


async def test_full_lifecycle_add_update_delete_ignore(service: MemoryService):
    # Session 1: botched rate limiting + cat small talk -> ADD + IGNORE
    s1 = await service.ingest_session(
        USER, "s1", card([ev("Rate Limiting", 2)]),
        ["Hi, my cat jumped on my desk, sorry!", "We just used a counter."],
    )
    assert ("Rate Limiting", MemoryOp.ADD) in ops(s1)
    assert ("Small talk", MemoryOp.IGNORE) in ops(s1)
    mems = service.store.list_memories(USER)
    assert len(mems) == 1 and mems[0].category == MemoryCategory.WEAK_AREA
    assert mems[0].latest_score == 2

    # Session 2: medium improvement -> UPDATE (still active)
    s2 = await service.ingest_session(USER, "s2", card([ev("Rate Limiting", 3)]))
    assert ("Rate Limiting", MemoryOp.UPDATE) in ops(s2)
    mem = service.store.list_memories(USER)[0]
    assert mem.latest_score == 3 and mem.times_observed == 2 and mem.status == MemoryStatus.ACTIVE
    assert len(service.store.list_memories(USER)) == 1  # updated in place, not duplicated

    # Session 3: nailed it twice -> DELETE (resolved)
    s3 = await service.ingest_session(
        USER, "s3", card([ev("Rate Limiting", 5, 1), ev("Rate Limiting", 5, 2)])
    )
    assert ("Rate Limiting", MemoryOp.DELETE) in ops(s3)
    mem = service.store.list_memories(USER)[0]
    assert mem.status == MemoryStatus.RESOLVED

    # Audit trail tells the whole story, newest first
    log = service.store.get_audit_log(USER)
    assert [a.op for a in log if a.topic == "Rate Limiting"] == [
        MemoryOp.DELETE, MemoryOp.UPDATE, MemoryOp.ADD,
    ]
    assert any(a.before_score == 2 and a.after_score == 3 for a in log)


async def test_similar_wording_updates_instead_of_duplicating(service: MemoryService):
    await service.ingest_session(USER, "s1", card([ev("SQL Indexing", 2)]))
    result = await service.ingest_session(USER, "s2", card([ev("PostgreSQL indexing", 4)]))
    assert ("PostgreSQL indexing", MemoryOp.UPDATE) in ops(result)
    assert len(service.store.list_memories(USER)) == 1


async def test_one_lucky_answer_does_not_retire_weak_area(service: MemoryService):
    await service.ingest_session(USER, "s1", card([ev("Redis Caching", 2)]))
    result = await service.ingest_session(USER, "s2", card([ev("Redis Caching", 5)]))
    assert ("Redis Caching", MemoryOp.UPDATE) in ops(result)
    assert service.store.list_memories(USER)[0].status == MemoryStatus.ACTIVE
    # ...but a second consistently-strong session does
    result = await service.ingest_session(USER, "s3", card([ev("Redis Caching", 4)]))
    assert ("Redis Caching", MemoryOp.DELETE) in ops(result)


async def test_topic_not_asked_leaves_memory_untouched(service: MemoryService):
    await service.ingest_session(USER, "s1", card([ev("Rate Limiting", 2)]))
    before = service.store.list_memories(USER)[0]
    await service.ingest_session(USER, "s2", card([ev("Kafka", 4)]))
    after = service.store.get(before.id)
    assert after.status == MemoryStatus.ACTIVE and after.latest_score == 2


async def test_duplicate_observation_is_ignored(service: MemoryService):
    await service.ingest_session(USER, "s1", card([ev("Rate Limiting", 2)]))
    result = await service.ingest_session(USER, "s2", card([ev("Rate Limiting", 2)]))
    assert ("Rate Limiting", MemoryOp.IGNORE) in ops(result)
    assert service.store.list_memories(USER)[0].times_observed == 1


async def test_regression_reactivates_resolved_memory(service: MemoryService):
    await service.ingest_session(USER, "s1", card([ev("Rate Limiting", 2)]))
    await service.ingest_session(USER, "s2", card([ev("Rate Limiting", 5, 1), ev("Rate Limiting", 5, 2)]))
    assert service.store.list_memories(USER)[0].status == MemoryStatus.RESOLVED
    result = await service.ingest_session(USER, "s3", card([ev("Rate Limiting", 2)]))
    assert ("Rate Limiting", MemoryOp.UPDATE) in ops(result)
    assert service.store.list_memories(USER)[0].status == MemoryStatus.ACTIVE


async def test_memories_are_isolated_per_user(service: MemoryService):
    await service.ingest_session("alex", "s1", card([ev("Rate Limiting", 2)]))
    await service.ingest_session("sam", "s1", card([ev("Rate Limiting", 5, 1), ev("Rate Limiting", 5, 2)]))
    assert service.store.list_memories("alex")[0].latest_score == 2
    assert service.store.list_memories("sam")[0].category == MemoryCategory.VERIFIED_STRENGTH


def test_extractor_skips_intro_and_prompt_injection():
    evals = [
        ev("Introduction", 2, stage=InterviewStage.INTRO),
        TurnEvaluation(turn_id=2, stage=InterviewStage.CORE_QUESTIONS, topic="Redis", technical_depth=1,
                       clarity=1, role_alignment=1, prompt_injection_detected=True),
    ]
    assert extract_observations(evals) == []


def test_extractor_flags_low_clarity_habit_and_noise():
    obs = extract_observations([ev("Kafka", 3, clarity=2)], ["can you hear me? my dog is barking"])
    cats = {(o.topic, o.category, o.is_noise) for o in obs}
    assert ("Answer clarity", MemoryCategory.COMMUNICATION_HABIT, False) in cats
    assert ("Small talk", MemoryCategory.COMMUNICATION_HABIT, True) in cats


# ── Judge (LLM) path ────────────────────────────────────────────────────────

class FakeJudge:
    def __init__(self, decision: Optional[MemoryDecision]) -> None:
        self.decision = decision

    async def decide(self, observation, candidates, session_id=""):
        return self.decision


async def test_llm_judge_cannot_retire_weak_area_without_evidence():
    store = MemoryStore(":memory:")
    base = MemoryService(store)
    await base.ingest_session(USER, "s1", card([ev("Rate Limiting", 2)]))
    target = store.list_memories(USER)[0]
    rec = Reconciler(store, judge=FakeJudge(MemoryDecision(op=MemoryOp.DELETE, target_memory_id=target.id)))
    obs = Observation(category=MemoryCategory.VERIFIED_STRENGTH, topic="Rate Limiting",
                      summary="ok", score=5, turns_observed=1, strong_turns=1)
    audit = await rec.reconcile(USER, "s2", [obs])
    assert audit[0].op == MemoryOp.UPDATE
    assert store.get(target.id).status == MemoryStatus.ACTIVE


async def test_invalid_judge_output_falls_back_to_rules():
    store = MemoryStore(":memory:")
    rec = Reconciler(store, judge=FakeJudge(MemoryDecision(op=MemoryOp.UPDATE, target_memory_id="mem_ghost")))
    obs = Observation(category=MemoryCategory.WEAK_AREA, topic="Kafka", summary="weak", score=2)
    audit = await rec.reconcile(USER, "s1", [obs])
    assert audit[0].op == MemoryOp.ADD


async def test_gateway_judge_parses_json_and_survives_garbage():
    from app.gateway.providers.mock_llm import MockLLMProvider
    from app.gateway.router import LLMGateway

    obs = Observation(category=MemoryCategory.WEAK_AREA, topic="Kafka", summary="weak", score=2)
    good = LLMGateway(MockLLMProvider(reply_text='Sure: {"op":"ADD","reason":"new"}'))
    decision = await LLMMemoryJudge(good).decide(obs, [])
    assert decision is not None and decision.op == MemoryOp.ADD

    bad = LLMGateway(MockLLMProvider(reply_text="not json at all"))
    assert await LLMMemoryJudge(bad).decide(obs, []) is None


# ── Injector ────────────────────────────────────────────────────────────────

async def test_injector_caps_at_three_and_stays_in_budget(service: MemoryService):
    for i, topic in enumerate(["Rate Limiting", "Redis Caching", "Kafka", "Docker", "SQL Indexing"]):
        await service.ingest_session(USER, f"s{i}", card([ev(topic, 2)]))
    jd = "Backend role: rate limiting, Redis caching, Kafka, Docker, SQL indexing"
    note, used = build_coaching_note(service.store, USER, jd, ["Rate Limiting", "Redis", "Kafka", "Docker", "SQL"])
    assert len(used) == 3
    from app.gateway.pricing import estimate_tokens
    assert estimate_tokens(note) <= 120
    assert "Past-session context" in note


async def test_injector_skips_irrelevant_topics_and_resolved_memories(service: MemoryService):
    await service.ingest_session(USER, "s1", card([ev("Raft Consensus", 2)]))
    await service.ingest_session(USER, "s2", card([ev("Rate Limiting", 2)]))
    await service.ingest_session(USER, "s3", card([ev("Rate Limiting", 5, 1), ev("Rate Limiting", 5, 2)]))
    note, used = build_coaching_note(
        service.store, USER, "Frontend React engineer. React, TypeScript, CSS.", ["React", "TypeScript"]
    )
    assert note == "" and used == []


async def test_returning_candidate_plan_gets_note_and_weak_topic_first(service: MemoryService):
    from app.documents.briefing import build_interview_plan

    await service.ingest_session(USER, "s1", card([ev("Rate Limiting", 2)]))
    plan = build_interview_plan(
        "Alex Chen\n- Built Redis caching and Kafka pipelines in Python at scale.",
        "Senior Backend Engineer\n- Python, Redis, Kafka, rate limiting.",
    ).model_copy(update={"user_id": USER})
    assert plan.core_questions[0].topic != "Rate Limiting"
    personalized = service.personalize_plan(plan)
    assert "Rate Limiting (2/5)" in personalized.coaching_note
    assert personalized.core_questions[0].topic == "Rate Limiting"
    assert len(personalized.core_questions) == len(plan.core_questions)
    # new user -> untouched
    assert service.personalize_plan(plan.model_copy(update={"user_id": "nobody"})).coaching_note == ""
