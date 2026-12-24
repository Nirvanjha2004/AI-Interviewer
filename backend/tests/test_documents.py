from __future__ import annotations

import io

import pytest
from pypdf import PdfWriter

from app.documents.briefing import build_interview_plan
from app.documents.parser import extract_document_text


def _make_blank_pdf_bytes() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_extract_document_text_handles_txt_and_markdown():
    raw = b"  Senior Backend Engineer\r\n\r\nBuilt Redis caching & Postgres pipelines.  "
    text = extract_document_text(raw, filename="resume.txt")
    assert "Senior Backend Engineer" in text
    assert "Redis caching" in text
    assert "\r" not in text


def test_extract_document_text_accepts_valid_pdf_bytes():
    pdf_bytes = _make_blank_pdf_bytes()
    text = extract_document_text(pdf_bytes, filename="resume.pdf")
    assert isinstance(text, str)


def test_extract_document_text_rejects_empty_text():
    with pytest.raises(ValueError):
        extract_document_text(b"   \n  ", filename="empty.txt")


def test_build_interview_plan_grounds_questions_in_resume_and_jd():
    resume = (
        "Alex Chen - Backend Engineer\n"
        "Experience:\n"
        "- Built Payment Retry Service in Python and FastAPI handling 10k req/min.\n"
        "- Scaled PostgreSQL indexing and Redis caching to cut p95 latency by 60%.\n"
        "- Led migration to Docker and Kubernetes on AWS.\n"
    )
    jd = (
        "Senior Backend Engineer\n"
        "Requirements:\n"
        "- Strong Python and FastAPI microservices experience.\n"
        "- Deep expertise in PostgreSQL query optimization and Redis caching.\n"
        "- Experience designing reliable distributed systems and rate limiting.\n"
    )

    plan = build_interview_plan(resume_text=resume, jd_text=jd)

    assert plan.role_title
    assert len(plan.resume_highlights) >= 2
    assert len(plan.jd_skills) >= 2
    assert 3 <= len(plan.core_questions) <= 4
    # Questions must reference real skills/projects from the resume + JD
    combined_q = " ".join(q.question.lower() for q in plan.core_questions)
    assert any(k in combined_q for k in ("redis", "postgres", "fastapi", "python", "payment"))
    assert all(len(q.rubric_bullets) >= 2 for q in plan.core_questions)


def test_two_skills_sharing_one_resume_bullet_do_not_quote_it_twice():
    from app.documents.briefing import build_interview_plan

    plan = build_interview_plan(
        "Alex Chen\n- Built Payment Retry Service in Python and FastAPI handling 10k req/min.",
        "Backend Engineer\n- Python and FastAPI services.",
    )
    anchors = [q.resume_anchor for q in plan.core_questions if q.resume_anchor]
    assert len(anchors) == len(set(anchors))
    quoted = [q.question for q in plan.core_questions if "On your resume you mentioned" in q.question]
    assert len(quoted) == len(set(q.split("Walk me through")[0] for q in quoted))
