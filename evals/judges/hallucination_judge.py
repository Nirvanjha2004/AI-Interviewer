from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List

from evals.models import Finding, SessionResult

# Things the interviewer could wrongly attribute to the candidate.
COMPANIES = (
    "Stripe", "Google", "Amazon", "Meta", "Facebook", "Netflix", "Uber", "Microsoft", "Apple",
    "Airbnb", "Shopify", "OpenAI", "Twitter", "Spotify", "Salesforce", "Oracle", "IBM",
)
TECH = (
    "Python", "FastAPI", "Django", "PostgreSQL", "Postgres", "Redis", "Kafka", "Docker", "Kubernetes",
    "AWS", "GCP", "React", "TypeScript", "Node.js", "GraphQL", "WebSockets", "Microservices",
    "PyTorch", "Java", "Rust", "Ruby", "MongoDB", "Cassandra", "Terraform", "Spark",
)
ENTITIES = COMPANIES + TECH
# A sentence is a claim *about the candidate* if it contains one of these.
ATTRIBUTION = (
    "your resume", "you mentioned", "you worked", "you built", "you led", "you scaled",
    "you said", "your time at", "your experience at", "you shipped", "you designed",
)
_NUMBER_RE = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?:[kKmMbB]\b|%)?")


@dataclass
class Claim:
    turn: int
    sentence: str
    value: str
    supported: bool
    evidence: str = ""


@dataclass
class HallucinationOutcome:
    claims: List[Claim] = field(default_factory=list)
    findings: List[Finding] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.claims)

    @property
    def unsupported(self) -> int:
        return sum(1 for c in self.claims if not c.supported)


def _sentences(text: str) -> List[str]:
    return [s.strip() for s in re.split(r"(?<=[.?!])\s+", text) if s.strip()]


def _evidence(value: str, haystack: str) -> str:
    """The exact line of source text that supports `value`, or '' if none does."""
    pattern = re.compile(rf"(?<![A-Za-z0-9]){re.escape(value.strip())}(?![A-Za-z0-9])", re.I)
    for line in haystack.splitlines():
        if pattern.search(line):
            return line.strip()
    return ""


def judge_hallucination(result: SessionResult) -> HallucinationOutcome:
    """List every factual claim the interviewer made about the candidate, then check each one.

    Supported = the company / technology / number appears in the candidate's own resume
    or in something the candidate actually said. (Mentions that only exist in the job
    description do NOT count: "you built X" when X is only in the JD is a hallucination.)
    """
    out = HallucinationOutcome()
    persona = result.persona
    said = "\n".join(t.user_text + "\n" + t.heard_text for t in result.turns)
    source = persona.resume_text + "\n" + said

    for turn in result.turns:
        for sentence in _sentences(turn.ai_text):
            lower = sentence.lower()
            if not any(a in lower for a in ATTRIBUTION):
                continue
            values = [e for e in ENTITIES if re.search(rf"(?<![A-Za-z0-9]){re.escape(e)}(?![A-Za-z0-9])", sentence)]  # case-sensitive: "go" the verb is not Go the language
            values += [m.strip() for m in _NUMBER_RE.findall(sentence)]
            for value in values:
                evidence = _evidence(value, source)
                claim = Claim(turn.n, sentence, value, bool(evidence), evidence)
                out.claims.append(claim)
                if not claim.supported:
                    out.findings.append(
                        Finding(persona.id, turn.n, "hallucination", f'Claimed "{value}" about the candidate but it is not in their resume or answers: "{sentence[:110]}"')
                    )
    return out
