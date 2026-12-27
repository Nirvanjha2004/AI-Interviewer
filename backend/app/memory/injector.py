from __future__ import annotations

import time
from typing import List, Sequence, Tuple

import numpy as np

from app.gateway.pricing import estimate_tokens
from app.memory.embeddings import cosine
from app.memory.schemas import MemoryCategory, MemoryItem, MemoryStatus
from app.memory.store import MemoryStore

MAX_MEMORIES = 3
TOKEN_BUDGET = 120
MIN_RELEVANCE = 0.35
HABIT_RELEVANCE = 0.5


def _relevance(
    store: MemoryStore, item: MemoryItem, jd_text: str, skill_vecs: Sequence[np.ndarray]
) -> float:
    """How much does this memory matter for the NEW job description (0..1)?"""
    if item.category == MemoryCategory.COMMUNICATION_HABIT:
        return HABIT_RELEVANCE  # delivery habits travel across roles
    if item.topic.lower() in jd_text.lower():
        return 1.0
    topic_vec = store.embedder.embed(item.topic)
    return max((cosine(topic_vec, v) for v in skill_vecs), default=0.0)


def rank_memories(
    store: MemoryStore,
    user_id: str,
    jd_text: str,
    jd_skills: Sequence[str],
    min_relevance: float = MIN_RELEVANCE,
) -> List[Tuple[MemoryItem, float]]:
    skill_vecs = [store.embedder.embed(s) for s in jd_skills]
    now = time.time()
    ranked: List[Tuple[MemoryItem, float]] = []
    for item in store.list_memories(user_id, status=MemoryStatus.ACTIVE):
        if item.category == MemoryCategory.VERIFIED_STRENGTH:
            continue
        relevance = _relevance(store, item, jd_text, skill_vecs)
        if relevance < min_relevance:
            continue  # e.g. never quiz a CSS interview on Raft consensus
        weakness = (5.0 - item.latest_score) / 4.0 if item.latest_score is not None else 0.5
        age_days = max(0.0, (now - item.updated_at) / 86400.0)
        recency = 1.0 / (1.0 + age_days / 14.0)
        ranked.append((item, 0.5 * relevance + 0.35 * max(0.0, weakness) + 0.15 * recency))
    ranked.sort(key=lambda pair: pair[1], reverse=True)
    return ranked


def build_coaching_note(
    store: MemoryStore,
    user_id: str,
    jd_text: str,
    jd_skills: Sequence[str],
    max_items: int = MAX_MEMORIES,
    token_budget: int = TOKEN_BUDGET,
) -> Tuple[str, List[MemoryItem]]:
    """Return (note, memories_used): a short briefing for session N+1, or ("", []) if nothing applies."""
    top = [item for item, _ in rank_memories(store, user_id, jd_text, jd_skills)[:max_items]]

    while top:
        gaps = "; ".join(
            f"{m.topic} ({m.latest_score:g}/5)" if m.latest_score is not None else m.topic
            for m in top
        )
        note = (
            f"Past-session context: earlier practice showed gaps in: {gaps}. "
            "Weave in one or two natural follow-ups testing whether they have closed these gaps. "
            "Never say you remember past sessions or sound scripted."
        )
        if estimate_tokens(note) <= token_budget:
            return note, top
        top = top[:-1]  # stay inside the token budget
    return "", []


def prioritize_questions(questions: list, memories: Sequence[MemoryItem]) -> list:
    """Stable reorder: questions on remembered weak topics go first."""
    weak_topics = {m.topic.lower() for m in memories if m.category == MemoryCategory.WEAK_AREA}
    return sorted(questions, key=lambda q: 0 if q.topic.lower() in weak_topics else 1)
