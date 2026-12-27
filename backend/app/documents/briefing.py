from __future__ import annotations

import re
import uuid
from typing import List

from app.agents.schemas import CoreQuestion, InterviewPlan
from app.agents.words import word_pattern
from app.voice.key_terms import find_key_terms

# Common engineering skills we can spot instantly without any external LLM call
KNOWN_SKILLS = [
    "Python",
    "FastAPI",
    "Django",
    "PostgreSQL",
    "Postgres",
    "Redis",
    "Kafka",
    "Docker",
    "Kubernetes",
    "AWS",
    "GCP",
    "React",
    "TypeScript",
    "Node.js",
    "GraphQL",
    "WebSockets",
    "Microservices",
    "Distributed Systems",
    "Rate Limiting",
    "CI/CD",
    "SQL",
    "PyTorch",
    "LLM",
    "System Design",
]


# Lines that introduce a document and say nothing themselves.
_HEADINGS = re.compile(
    r"^(resume|résumé|cv|curriculum vitae|profile|about( the job| the role| us)?|overview|"
    r"job description|position summary|who we are)\s*:?$",
    re.I,
)
_ROLE_WORDS = word_pattern(
    r"engineer|developer|scientist|analyst|manager|architect|designer|intern|consultant|lead|sde|devops"
)
_MAX_TITLE_WORDS = 9

# How each known skill may be written. React is also an everyday word, so it needs the capital.
_SKILL_FORMS = {
    "Microservices": r"microservices?",
    "WebSockets": r"web ?sockets?",
    "LLM": r"llms?",
    "Postgres": r"postgres",
}
_SKILL_PATTERNS = {
    skill: word_pattern(
        _SKILL_FORMS.get(skill, re.escape(skill)), 0 if skill == "React" else re.IGNORECASE
    )
    for skill in KNOWN_SKILLS
}


def _content_lines(text: str) -> List[str]:
    return [ln.strip() for ln in text.splitlines() if ln.strip() and not _HEADINGS.match(ln.strip())]


def _extract_candidate_name(resume_text: str) -> str:
    first_line = next(iter(_content_lines(resume_text)), "")
    if not first_line:
        return "Candidate"
    # Handle "Alex Chen - Backend Engineer" or "Alex Chen | Senior Engineer"
    name = re.split(r"[-|•,:]", first_line)[0].strip()
    if 1 <= len(name.split()) <= 4 and len(name) <= 45:
        return name
    return "Candidate"


def _extract_role_title(jd_text: str) -> str:
    """The first short line that names a role. A sentence about the company is not a title."""
    lines = [
        re.sub(r"^(job title|role|title|position)\s*:\s*", "", ln, flags=re.I).strip()
        for ln in _content_lines(jd_text)
    ]
    short = [ln for ln in lines if ln and len(ln.split()) <= _MAX_TITLE_WORDS and not ln.endswith(".")]
    title = next((ln for ln in short if _ROLE_WORDS.search(ln)), None)
    if title is None:  # an unusual role name is fine, if it is the very first line
        title = lines[0] if lines and short and lines[0] == short[0] else "Software Engineer"
    return title[:70]


def _extract_resume_highlights(resume_text: str) -> List[str]:
    bullets: List[str] = []
    for line in resume_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(("-", "*", "•")) or any(
            verb in stripped.lower() for verb in ("built ", "scaled ", "led ", "designed ", "reduced ")
        ):
            clean = stripped.lstrip("-*• ").strip()
            if len(clean) >= 15:
                bullets.append(clean[:160])
    if not bullets:
        # Fall back to first 3 non-empty lines
        bullets = [ln.strip()[:160] for ln in resume_text.splitlines() if len(ln.strip()) >= 15][:3]
    return bullets[:4]


def _extract_skills(text: str) -> List[str]:
    found: List[str] = []
    for skill in KNOWN_SKILLS:
        if _SKILL_PATTERNS[skill].search(text):
            canonical = "PostgreSQL" if skill == "Postgres" else skill
            if canonical not in found:
                found.append(canonical)
    return found


def build_interview_plan(
    resume_text: str,
    jd_text: str,
    plan_id: str | None = None,
) -> InterviewPlan:
    """Create a compact, grounded Pre-Interview Prep Sheet before the voice call begins."""
    candidate_name = _extract_candidate_name(resume_text)
    role_title = _extract_role_title(jd_text)
    highlights = _extract_resume_highlights(resume_text)

    jd_skills = _extract_skills(jd_text)
    resume_skills = _extract_skills(resume_text)
    if not jd_skills:
        jd_skills = resume_skills[:4] or ["System Design", "API Reliability", "Debugging"]

    # Prioritize overlapping skills first, then JD-only must-haves
    overlap = [s for s in jd_skills if s in resume_skills]
    jd_only = [s for s in jd_skills if s not in overlap]
    ordered_topics = (overlap + jd_only)[:4]

    core_questions: List[CoreQuestion] = []
    used_anchors: set[str] = set()
    for idx, topic in enumerate(ordered_topics):
        # One resume bullet backs at most one question, so the interviewer never quotes it twice.
        anchor = next(
            (h for h in highlights if topic.lower() in h.lower() and h not in used_anchors), None
        )
        if anchor:
            used_anchors.add(anchor)
        if anchor:
            question = (
                f"On your resume you mentioned: {anchor.rstrip('.')}. "
                f"Walk me through the trickiest {topic} bottleneck you solved there and what trade-offs you made."
            )
        else:
            question = (
                f"This {role_title} role relies heavily on {topic}. "
                f"How would you design and safeguard a production {topic} component under sudden traffic spikes?"
            )
        core_questions.append(
            CoreQuestion(
                topic=topic,
                question=question,
                rubric_bullets=[
                    f"Explains concrete {topic} architecture decisions and real bottlenecks",
                    "Discusses measurable trade-offs, failure modes, or latency/cost impact",
                    "Gives grounded specifics rather than surface-level buzzwords",
                ],
                resume_anchor=anchor,
            )
        )

    # Always guarantee 3-4 core questions
    while len(core_questions) < 3:
        fallback_topic = ["System Reliability", "Testing & Observability", "Trade-off Analysis"][
            len(core_questions)
        ]
        core_questions.append(
            CoreQuestion(
                topic=fallback_topic,
                question=(
                    f"Tell me about a production incident or tough engineering trade-off you owned "
                    f"related to {fallback_topic}."
                ),
                rubric_bullets=[
                    "Describes root cause clearly and owns specific engineering actions",
                    "Explains preventative safeguards added afterward",
                ],
            )
        )

    return InterviewPlan(
        plan_id=plan_id or str(uuid.uuid4()),
        role_title=role_title,
        candidate_name=candidate_name,
        resume_highlights=highlights,
        jd_skills=jd_skills[:6],
        core_questions=core_questions[:4],
        resume_excerpt=resume_text[:1200],
        jd_excerpt=jd_text[:1200],
        key_terms=find_key_terms(jd_text, resume_text),
    )
