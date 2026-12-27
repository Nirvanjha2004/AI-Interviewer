# Eval harness (Phase 5)

Simulated candidates talk to the **real** server (real WebSocket, state machine, scorer, gateway, memory) and independent judges grade every run. A metric past its red line in `thresholds.yaml` exits with code 1.

```bash
# from the repo root, using the backend virtualenv
backend/.venv/Scripts/python -m evals.runner --suite ci            # all 33 personas, mock providers, ~80 s, free
backend/.venv/Scripts/python -m evals.runner --smoke               # 1-2 personas per category, ~45 s
backend/.venv/Scripts/python -m evals.runner --personas attack-01 strong-01
backend/.venv/Scripts/python -m evals.runner --suite full          # live providers from backend/.env (costs money)

# prove the gate catches regressions (both should exit 1)
backend/.venv/Scripts/python -m evals.runner --smoke --fault no-injection-guard
backend/.venv/Scripts/python -m evals.runner --smoke --fault slow-llm
```

Output: a terminal table plus `evals/out/<dir>/report.json` and `report.md` (also appended to the GitHub job summary in CI). Every finding names the persona and turn.

| Piece | Where |
|---|---|
| 33 personas, 6 categories | `personas/catalog.yaml` (+ `resumes/`, `jds/`) |
| Candidate bot, noise mixer | `simulator/` |
| Judges (rule-based, evidence-citing) | `judges/` |
| Gate rules | `thresholds.yaml` |
| Deliberate bugs for self-test | `faults.py` |

## What is and is not measured on mock providers (`--suite ci`)

- **Real signal:** state machine behaviour, planner output, prompt-injection handling and score manipulation, barge-in stop latency and stale-audio flush, VAD vs. background noise, cost accounting plumbing, and pipeline latency overhead (a regression in our code moves it).
- **Weak signal:** hallucination and relevance. The judges are real, but mock replies are templated, so they can only fail on planner / state-machine bugs, not on wording from a real LLM. The scorecard says so.
- **Not measured:** true end-to-end TTFA, STT accuracy, TTS speed, live-LLM answer quality. Those need `--suite full`.

The mock TTS "speaks" in (roughly) real time, so a 13-turn interview takes ~45 s of wall-clock; the suite runs all personas concurrently, so the total stays near the slowest one.
