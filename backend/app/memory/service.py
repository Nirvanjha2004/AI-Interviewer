from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import DefaultDict, List, Optional, Sequence

from app.agents.schemas import FinalScorecard, InterviewPlan
from app.memory.extractor import extract_observations
from app.memory.injector import build_coaching_note, prioritize_questions
from app.memory.reconciler import MemoryJudge, Reconciler
from app.memory.schemas import MemoryAuditEntry, SessionMemoryResult
from app.memory.store import MemoryStore


class MemoryService:
    """Glue: wrap-up -> extract -> reconcile (write path), and new-plan -> inject (read path)."""

    def __init__(self, store: MemoryStore, judge: Optional[MemoryJudge] = None) -> None:
        self.store = store
        self.reconciler = Reconciler(store, judge=judge)
        # One notebook is updated by one session at a time, or both would add the same topic.
        self._locks: DefaultDict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def ingest_session(
        self,
        user_id: str,
        session_id: str,
        scorecard: FinalScorecard,
        user_turns: Sequence[str] = (),
    ) -> SessionMemoryResult:
        if not user_id:
            return SessionMemoryResult(session_id=session_id, audit=[])
        observations = extract_observations(scorecard.turn_evaluations, user_turns)
        async with self._locks[user_id]:
            audit: List[MemoryAuditEntry] = await self.reconciler.reconcile(
                user_id, session_id, observations
            )
        return SessionMemoryResult(session_id=session_id, audit=audit)

    def personalize_plan(self, plan: InterviewPlan) -> InterviewPlan:
        """Attach the returning-candidate coaching note and surface weak-topic questions first."""
        if not plan.user_id:
            return plan
        note, used = build_coaching_note(
            self.store, plan.user_id, jd_text=plan.jd_excerpt, jd_skills=plan.jd_skills
        )
        if not note:
            return plan
        return plan.model_copy(
            update={
                "coaching_note": note,
                "core_questions": prioritize_questions(plan.core_questions, used),
            }
        )
