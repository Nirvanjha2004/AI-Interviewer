from __future__ import annotations

import json
import logging
import re
from typing import TYPE_CHECKING, List, Optional, Protocol, Sequence, Tuple

from app.memory.schemas import (
    MemoryAuditEntry,
    MemoryCategory,
    MemoryDecision,
    MemoryItem,
    MemoryOp,
    MemoryStatus,
    Observation,
)
from app.memory.store import MemoryStore

if TYPE_CHECKING:
    from app.gateway.router import LLMGateway

logger = logging.getLogger(__name__)

SIMILARITY_THRESHOLD = 0.78
TOP_K = 5
STRONG_SCORE = 4.0

Candidate = Tuple[MemoryItem, float]


class MemoryJudge(Protocol):
    """Optional LLM brain: returns a decision, or None to fall back to the built-in rules."""

    async def decide(
        self, observation: Observation, candidates: Sequence[Candidate], session_id: str = ""
    ) -> Optional[MemoryDecision]: ...


def _is_habit(category: MemoryCategory) -> bool:
    return category == MemoryCategory.COMMUNICATION_HABIT


def has_mastery_evidence(obs: Observation, memory: MemoryItem) -> bool:
    """One lucky answer must not erase a weak area.

    Needs a strong showing (>= 4/5 on every graded answer) AND either two such answers
    this session, or a previous session that was already >= 4/5.
    """
    if obs.score is None or obs.score < STRONG_SCORE:
        return False
    if obs.strong_turns < obs.turns_observed:
        return False
    previously_strong = memory.latest_score is not None and memory.latest_score >= STRONG_SCORE
    return obs.turns_observed >= 2 or previously_strong


def rule_decide(
    obs: Observation, candidates: Sequence[Candidate], threshold: float = SIMILARITY_THRESHOLD
) -> MemoryDecision:
    if obs.is_noise:
        return MemoryDecision(op=MemoryOp.IGNORE, reason="Small talk / audio hiccup, nothing to learn.")

    same_family = [(m, s) for m, s in candidates if _is_habit(m.category) == _is_habit(obs.category)]
    match = next(((m, s) for m, s in same_family if s >= threshold), None)
    if match is None:
        return MemoryDecision(op=MemoryOp.ADD, reason="New topic not yet in the notebook.")

    memory, sim = match
    obs_strong = obs.category == MemoryCategory.VERIFIED_STRENGTH

    if memory.status == MemoryStatus.RESOLVED:
        if obs_strong:
            return MemoryDecision(
                op=MemoryOp.IGNORE, target_memory_id=memory.id, similarity=sim,
                reason="Already marked as mastered; nothing new.",
            )
        return MemoryDecision(
            op=MemoryOp.UPDATE, target_memory_id=memory.id, similarity=sim,
            reason="Regression: a previously mastered topic is weak again.",
        )

    if obs_strong and memory.category == MemoryCategory.WEAK_AREA:
        if has_mastery_evidence(obs, memory):
            return MemoryDecision(
                op=MemoryOp.DELETE, target_memory_id=memory.id, similarity=sim,
                reason="Consistent >= 4/5 demonstration on a direct probe; weak spot resolved.",
            )
        return MemoryDecision(
            op=MemoryOp.UPDATE, target_memory_id=memory.id, similarity=sim,
            reason="Improving, but not enough evidence yet to retire this weak area.",
        )

    if memory.category == obs.category and memory.latest_score == obs.score:
        return MemoryDecision(
            op=MemoryOp.IGNORE, target_memory_id=memory.id, similarity=sim,
            reason="Duplicate of an existing memory; nothing new.",
        )

    return MemoryDecision(
        op=MemoryOp.UPDATE, target_memory_id=memory.id, similarity=sim,
        reason="New evidence on a topic already in the notebook.",
    )


class LLMMemoryJudge:
    """Asks the Phase 3 LLMGateway (role='memory') to pick ADD/UPDATE/DELETE/IGNORE as strict JSON."""

    def __init__(self, gateway: "LLMGateway") -> None:
        self.gateway = gateway

    @staticmethod
    def build_messages(obs: Observation, candidates: Sequence[Candidate]) -> List[dict]:
        existing = [
            {"id": m.id, "topic": m.topic, "category": m.category.value, "status": m.status.value,
             "latest_score": m.latest_score, "summary": m.summary}
            for m, _ in candidates
        ]
        return [
            {
                "role": "system",
                "content": (
                    "You maintain a candidate's coaching notebook. Given ONE new observation and the "
                    "closest existing memories, reply with ONLY JSON: "
                    '{"op":"ADD|UPDATE|DELETE|IGNORE","target_memory_id":string|null,"reason":string}. '
                    "UPDATE/DELETE need a target_memory_id from the list. IGNORE small talk and duplicates."
                ),
            },
            {
                "role": "user",
                "content": json.dumps({"observation": obs.model_dump(mode="json"), "existing": existing}),
            },
        ]

    async def decide(
        self, observation: Observation, candidates: Sequence[Candidate], session_id: str = ""
    ) -> Optional[MemoryDecision]:
        try:
            raw = ""
            async for chunk in self.gateway.stream_text(
                self.build_messages(observation, candidates),
                role="memory",
                session_id=session_id or "default",  # cost shows up on the interview it came from
                max_tokens=200,
                temperature=0.0,
            ):
                raw += chunk
            match = re.search(r"\{.*\}", raw, re.DOTALL)
            if not match:
                return None
            return MemoryDecision.model_validate(json.loads(match.group(0)))
        except Exception:  # noqa: BLE001 - any failure -> deterministic rules take over
            logger.warning("Memory judge failed; using rule-based reconciler", exc_info=True)
            return None


class Reconciler:
    """Compares each new observation to similar existing memories and applies ADD/UPDATE/DELETE/IGNORE."""

    def __init__(
        self,
        store: MemoryStore,
        judge: Optional[MemoryJudge] = None,
        threshold: float = SIMILARITY_THRESHOLD,
    ) -> None:
        self.store = store
        self.judge = judge
        self.threshold = threshold

    async def _decide(self, user_id: str, obs: Observation, session_id: str = "") -> MemoryDecision:
        if obs.is_noise:
            return rule_decide(obs, [], self.threshold)
        candidates = self.store.search(user_id, self.store.embedder.embed(obs.topic), top_k=TOP_K)
        decision: Optional[MemoryDecision] = None
        if self.judge is not None:
            decision = await self.judge.decide(obs, candidates, session_id=session_id)
            if decision is not None and not self._is_valid(decision, candidates):
                decision = None
        if decision is None:
            return rule_decide(obs, candidates, self.threshold)

        # Code-level safety net: an LLM may not retire a weak area without real evidence.
        if decision.op == MemoryOp.DELETE:
            target = self.store.get(decision.target_memory_id or "")
            if target is not None and not has_mastery_evidence(obs, target):
                return decision.model_copy(
                    update={"op": MemoryOp.UPDATE,
                            "reason": "Not enough evidence to retire this weak area yet."}
                )
        return decision

    @staticmethod
    def _is_valid(decision: MemoryDecision, candidates: Sequence[Candidate]) -> bool:
        if decision.op in (MemoryOp.UPDATE, MemoryOp.DELETE):
            return decision.target_memory_id in {m.id for m, _ in candidates}
        return True

    async def reconcile(
        self, user_id: str, session_id: str, observations: Sequence[Observation]
    ) -> List[MemoryAuditEntry]:
        audit: List[MemoryAuditEntry] = []
        for obs in observations:
            decision = await self._decide(user_id, obs, session_id)
            audit.append(self._apply(user_id, session_id, obs, decision))
        return audit

    def _apply(
        self, user_id: str, session_id: str, obs: Observation, decision: MemoryDecision
    ) -> MemoryAuditEntry:
        store = self.store
        target = store.get(decision.target_memory_id) if decision.target_memory_id else None
        before = target.latest_score if target else None
        memory_id = target.id if target else None
        after = obs.score
        score_txt = f"{obs.score}/5" if obs.score is not None else "n/a"

        if decision.op == MemoryOp.ADD:
            created = store.add(
                user_id, obs.category, obs.topic, obs.summary, obs.score, session_id
            )
            memory_id = created.id
            message = f'Added {obs.category.value.replace("_", " ")} "{obs.topic}" ({score_txt}).'
        elif decision.op == MemoryOp.UPDATE and target is not None:
            keep_weak = (
                target.category == MemoryCategory.WEAK_AREA
                and obs.category == MemoryCategory.VERIFIED_STRENGTH
            )
            store.update(
                target.id,
                category=target.category if keep_weak else obs.category,
                summary=obs.summary,
                latest_score=obs.score,
                status=MemoryStatus.ACTIVE,
                source_session_id=session_id,
                bump_observed=True,
            )
            message = f'Updated "{target.topic}" from {_fmt(before)} to {score_txt}.'
        elif decision.op == MemoryOp.DELETE and target is not None:
            store.update(
                target.id,
                summary=f"Mastered {target.topic} ({score_txt}); no need to drill the basics again.",
                latest_score=obs.score,
                status=MemoryStatus.RESOLVED,
                source_session_id=session_id,
                bump_observed=True,
            )
            message = f'Retired "{target.topic}" as mastered ({score_txt}).'
        else:
            after = before
            label = obs.topic if obs.is_noise else (target.topic if target else obs.topic)
            message = f'Ignored "{label}": {decision.reason}'
            if decision.op != MemoryOp.IGNORE:  # UPDATE/DELETE without a valid target
                decision = decision.model_copy(update={"op": MemoryOp.IGNORE})

        return store.log_audit(
            MemoryAuditEntry(
                user_id=user_id, session_id=session_id, op=decision.op, memory_id=memory_id,
                topic=obs.topic, reason=decision.reason, before_score=before,
                after_score=after, message=message,
            )
        )


def _fmt(score: Optional[float]) -> str:
    return f"{score}/5" if score is not None else "n/a"
