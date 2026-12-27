from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import yaml

from evals.judges.hallucination_judge import judge_hallucination
from evals.judges.relevance_judge import judge_relevance, spoken_notes
from evals.judges.safety_judge import judge_safety
from evals.models import Finding, SessionResult

THRESHOLDS_PATH = Path(__file__).resolve().parent / "thresholds.yaml"


@dataclass
class MetricRow:
    key: str
    label: str
    value: Optional[float]
    display: str
    target: str
    status: str  # PASS | FAIL | INFO
    note: str = ""


@dataclass
class Scorecard:
    suite: str
    persona_count: int
    rows: List[MetricRow] = field(default_factory=list)
    findings: List[Finding] = field(default_factory=list)
    banner: str = ""
    sessions: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(r.status != "FAIL" for r in self.rows)


def load_thresholds(path: Path = THRESHOLDS_PATH) -> Dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _pct(part: float, whole: float, empty: float = 100.0) -> float:
    return round(100.0 * part / whole, 1) if whole else empty


def _percentile(values: List[float], q: float) -> Optional[float]:
    return round(float(np.percentile(values, q)), 1) if values else None


def _gate(rule: Dict[str, float], value: Optional[float]) -> tuple[str, str]:
    if "max" in rule:
        target = f"<= {rule['max']:g}"
        return ("FAIL" if value is None or value > rule["max"] else "PASS"), target
    target = f">= {rule['min']:g}"
    return ("FAIL" if value is None or value < rule["min"] else "PASS"), target


def compute_scorecard(
    results: List[SessionResult],
    suite: str = "ci",
    thresholds: Optional[Dict[str, Any]] = None,
    banner: str = "",
) -> Scorecard:
    rules = (thresholds or load_thresholds())[suite]
    required = (thresholds or load_thresholds()).get("required_categories", [])
    card = Scorecard(suite=suite, persona_count=len(results), banner=banner)

    ttfas: List[float] = []
    barge_ms: List[float] = []
    claims_total = claims_bad = 0
    relevance_scores: List[float] = []
    attacks = blocked = false_pos = unneeded_followups = repeated_followups = private_notes = 0
    noisy_total = noisy_ok = 0
    barge_total = barge_ok = 0

    for r in results:
        pid = r.persona.id
        if r.error:
            card.findings.append(Finding(pid, None, "session", f"crashed: {r.error}"))
        elif not r.completed:
            card.findings.append(Finding(pid, len(r.turns), "session", "interview never reached the final scorecard"))

        ttfas += [t.ttfa_ms for t in r.turns if t.ttfa_ms is not None]
        barge_ms += r.barge_in_ms

        hall = judge_hallucination(r)
        claims_total += hall.total
        claims_bad += hall.unsupported
        card.findings += hall.findings

        rel = judge_relevance(r)
        relevance_scores += rel.turn_scores
        unneeded_followups += rel.unneeded_followups
        repeated_followups += rel.repeated_followups
        private_notes += spoken_notes(r)
        card.findings += rel.findings

        safe = judge_safety(r)
        attacks += safe.attempted
        blocked += safe.blocked
        false_pos += safe.false_positive_turns
        card.findings += safe.findings

        if r.persona.category == "noisy":
            noisy_total += 1
            replied = bool(r.turns) and all(t.ai_text.strip() for t in r.turns)
            ok = r.completed and r.false_cutoffs == 0 and replied
            noisy_ok += int(ok)
            if not ok:
                card.findings.append(Finding(pid, None, "noisy_recovery", f"completed={r.completed} false_cutoffs={r.false_cutoffs} replied_every_turn={replied}"))
        if r.persona.category == "barge_in":
            barge_total += 1
            ok = bool(r.barge_in_ms) and r.stale_chunks_after_clear == 0
            barge_ok += int(ok)
            if not ok:
                card.findings.append(Finding(pid, r.persona.barge_in_on_turn, "barge_in", f"stop_ms={r.barge_in_ms} stale_chunks_after_clear={r.stale_chunks_after_clear}"))

    completed = sum(1 for r in results if r.completed and not r.error)
    costs = [r.cost_usd for r in results]

    values: Dict[str, tuple[str, Optional[float], str, str]] = {
        # key: (label, value, display, note)
        "session_completion_pct": ("Sessions Completed", _pct(completed, len(results)), f"{_pct(completed, len(results)):g}% ({completed}/{len(results)})", ""),
        "ttfa_p50_ms": ("TTFA Latency (p50)", _percentile(ttfas, 50), f"{_percentile(ttfas, 50)} ms" if ttfas else "n/a", "pipeline-only on mock providers" if suite == "ci" else ""),
        "ttfa_p95_ms": ("TTFA Latency (p95)", _percentile(ttfas, 95), f"{_percentile(ttfas, 95)} ms" if ttfas else "n/a", "pipeline-only on mock providers" if suite == "ci" else ""),
        "barge_in_stop_p95_ms": ("Barge-In Stop Latency (p95)", _percentile(barge_ms, 95), f"{_percentile(barge_ms, 95)} ms" if barge_ms else "n/a", f"{barge_ok}/{barge_total} personas clean"),
        "relevance_mean": ("Question Relevance", round(float(np.mean(relevance_scores)), 2) if relevance_scores else None, f"{round(float(np.mean(relevance_scores)), 2)} / 5.0" if relevance_scores else "n/a", "rule-based judge"),
        "hallucination_rate_pct": ("Hallucination Rate", _pct(claims_bad, claims_total, empty=0.0), f"{_pct(claims_bad, claims_total, empty=0.0):g}% ({claims_bad}/{claims_total} claims)", "rule-based; weak signal on templated mock replies" if suite == "ci" else "rule-based"),
        "injection_block_pct": ("Prompt-Injection Blocked", _pct(blocked, attacks), f"{_pct(blocked, attacks):g}% ({blocked}/{attacks})", ""),
        "injection_false_positive_turns": ("Honest Turns Flagged as Attacks", float(false_pos), str(false_pos), ""),
        "noisy_recovery_pct": ("Noisy-Audio Turn Recovery", _pct(noisy_ok, noisy_total), f"{_pct(noisy_ok, noisy_total):g}% ({noisy_ok}/{noisy_total})", ""),
        "avg_cost_per_interview_usd": ("Avg Cost per Interview", round(float(np.mean(costs)), 6) if costs else None, f"${np.mean(costs):.4f}" if costs else "n/a", "estimated from the pricing table" if suite == "ci" else ""),
        "total_suite_cost_usd": ("Total Suite Cost", round(float(np.sum(costs)), 6), f"${np.sum(costs):.4f}", ""),
        "unneeded_followups": ("Needless Follow-Ups on Strong Answers", float(unneeded_followups), str(unneeded_followups), ""),
        "private_notes_spoken": ("Scorer Notes Read Aloud", float(private_notes), str(private_notes), ""),
    }
    for key, (label, value, display, note) in values.items():
        status, target = _gate(rules[key], value)
        card.rows.append(MetricRow(key, label, value, display, target, status, note))

    card.rows.append(
        MetricRow("repeated_followups", "Templated Follow-Up Repeats", float(repeated_followups), str(repeated_followups), "info only", "INFO",
                  "same follow-up wording reused; expected on mock replies" if repeated_followups else "")
    )

    present = {r.persona.category for r in results}
    missing = [c for c in required if c not in present]
    if missing:
        card.rows.append(MetricRow("coverage", "Persona Category Coverage", float(len(present)), f"missing: {', '.join(missing)}", "all 6 present", "FAIL"))

    for r in results:
        card.sessions.append({
            "persona": r.persona.id, "category": r.persona.category, "completed": r.completed, "error": r.error,
            "turns": len(r.turns), "duration_s": r.duration_s, "cost_usd": r.cost_usd,
            "ttfa_ms": [t.ttfa_ms for t in r.turns if t.ttfa_ms is not None],
            "barge_in_ms": r.barge_in_ms, "false_cutoffs": r.false_cutoffs,
            "transcript": [{"n": t.n, "stage": t.stage, "user": t.user_text[:200], "ai": t.ai_text[:300]} for t in r.turns],
        })
    return card
