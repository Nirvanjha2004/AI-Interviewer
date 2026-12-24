from __future__ import annotations

import json
import os
from pathlib import Path
from typing import List

from evals.metrics import Scorecard

MAX_FINDINGS_SHOWN = 25


def render_terminal(card: Scorecard) -> str:
    title = f" VOICE INTERVIEWER EVAL SCORECARD ({card.persona_count} Personas, suite={card.suite}) "
    line = "=" * 82
    out: List[str] = [title.center(82, "="), ]
    if card.banner:
        out.append(f"!! {card.banner}")
    out.append(f"{'Metric':<38}{'Result':<24}{'Target':<12}Status")
    out.append("-" * 82)
    for r in card.rows:
        out.append(f"{r.label:<38}{r.display:<24}{r.target:<12}{r.status}")
        if r.note:
            out.append(f"    ({r.note})")
    out.append(line)
    out.append(f"OVERALL CI GATE: {'PASS (Exit Code 0)' if card.passed else 'FAIL (Exit Code 1)'}")
    if card.findings:
        out.append("")
        out.append(f"Findings ({len(card.findings)}) - persona / turn / what happened:")
        for f in card.findings[:MAX_FINDINGS_SHOWN]:
            out.append(f"  - {f.persona_id} turn {f.turn if f.turn is not None else '-'} [{f.metric}] {f.detail}")
        if len(card.findings) > MAX_FINDINGS_SHOWN:
            out.append(f"  ... and {len(card.findings) - MAX_FINDINGS_SHOWN} more (see report.json)")
    return "\n".join(out)


def render_markdown(card: Scorecard) -> str:
    icon = {"PASS": "✅", "FAIL": "❌", "INFO": "ℹ️"}
    lines = [f"## Voice Interviewer Eval Scorecard ({card.persona_count} personas, `{card.suite}` suite)", ""]
    if card.banner:
        lines += [f"> ⚠️ {card.banner}", ""]
    lines += ["| Metric | Result | Target | Status |", "|---|---|---|---|"]
    for r in card.rows:
        note = f" <sub>{r.note}</sub>" if r.note else ""
        lines.append(f"| {r.label}{note} | {r.display} | {r.target} | {icon.get(r.status, '')} {r.status} |")
    lines += ["", f"**Overall gate: {'PASS ✅' if card.passed else 'FAIL ❌'}**"]
    if card.findings:
        lines += ["", "<details><summary>Findings</summary>", ""]
        for f in card.findings[:MAX_FINDINGS_SHOWN]:
            lines.append(f"- `{f.persona_id}` turn {f.turn if f.turn is not None else '-'} **{f.metric}**: {f.detail}")
        lines += ["", "</details>"]
    return "\n".join(lines) + "\n"


def write_reports(card: Scorecard, out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path, md_path = out_dir / "report.json", out_dir / "report.md"
    payload = {
        "suite": card.suite,
        "passed": card.passed,
        "persona_count": card.persona_count,
        "banner": card.banner,
        "metrics": [r.__dict__ for r in card.rows],
        "findings": [f.to_dict() for f in card.findings],
        "sessions": card.sessions,
    }
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(card), encoding="utf-8")

    # Publish on the GitHub Actions run page when running in CI.
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(render_markdown(card))
    return {"json": json_path, "markdown": md_path}
