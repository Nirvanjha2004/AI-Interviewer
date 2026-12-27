from __future__ import annotations

import hashlib
import re
from typing import Dict, List, Protocol, Sequence

import numpy as np

EMBED_DIM = 512

# Tiny offline "meaning map": different wordings of the same skill share a concept token,
# so "Postgres indexing" and "SQL B-tree optimization" land next to each other.
# A real embedding model (OpenAI / local) can replace this behind the Embedder protocol.
CONCEPT_GROUPS: Dict[str, Sequence[str]] = {
    "db_indexing": (
        "index", "indexes", "indexing", "b-tree", "btree", "b tree", "composite index",
        "query optimization", "query optimisation", "explain analyze", "query plan",
    ),
    "caching": (
        "cache", "caching", "redis", "memcached", "ttl", "invalidation", "stampede", "eviction",
    ),
    "rate_limiting": (
        "rate limit", "rate limiting", "rate limiter", "throttle", "throttling",
        "token bucket", "leaky bucket", "sliding window",
    ),
    "distributed_systems": (
        "distributed", "consensus", "raft", "paxos", "partition", "consistency",
        "eventual consistency", "distributed lock", "distributed locks",
    ),
    "messaging": ("kafka", "queue", "queues", "pubsub", "message broker", "backpressure"),
    "containers": ("docker", "kubernetes", "k8s", "container", "containers"),
    "frontend": ("react", "typescript", "css", "frontend", "front-end", "hooks"),
}

_TOKEN_RE = re.compile(r"[a-z0-9\-\.\+#]+")


class Embedder(Protocol):
    def embed(self, text: str) -> np.ndarray: ...


def _bucket(token: str) -> int:
    digest = hashlib.blake2b(token.encode("utf-8"), digest_size=4).digest()
    return int.from_bytes(digest, "little") % EMBED_DIM


def _concepts_in(text: str) -> List[str]:
    found: List[str] = []
    for concept, phrases in CONCEPT_GROUPS.items():
        if any(re.search(rf"(?<![a-z]){re.escape(p)}(?![a-z])", text) for p in phrases):
            found.append(concept)
    return found


class HashingEmbedder:
    """Deterministic, zero-dependency embedder: hashed word + concept features, L2-normalised.

    Good enough to spot that two short topic strings mean the same skill, and it runs
    offline in tests. Swap for a model-backed Embedder without touching the rest of Phase 4.
    """

    def embed(self, text: str) -> np.ndarray:
        lower = text.lower()
        vec = np.zeros(EMBED_DIM, dtype=np.float32)
        for tok in _TOKEN_RE.findall(lower):
            vec[_bucket(f"w:{tok}")] += 1.0
        for concept in _concepts_in(lower):
            vec[_bucket(f"c:{concept}")] += 3.0
        norm = float(np.linalg.norm(vec))
        return vec / norm if norm > 0 else vec


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))
