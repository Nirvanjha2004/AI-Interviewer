# Discussion notes, phase by phase

For a single list of every problem and change, see [CHANGES](../CHANGES.md).

Plain-English notes on how each phase works, what was broken and what is still open.

| Phase | Notes | Branch |
|---|---|---|
| 1. Voice loop | [phase-1](phase-1-voice-notes.md) | `feat/phase-1-voice-hardening` (PR #1) |
| 2. Interview brain | [phase-2](phase-2-brain-notes.md) | `feat/phase-2-brain` |
| 3. LLM gateway | [phase-3](phase-3-gateway-notes.md) | `feat/phase-3-gateway` |
| 4. Memory and accounts | [phase-4](phase-4-memory-notes.md) | `feat/phase-4-memory-hardening` |
| 5. Eval harness | [phase-5](phase-5-eval-notes.md) | `feat/phase-5-eval-hardening` |

| After 5. Real LLM tuning | [live LLM](live-llm-notes.md) | `feat/live-llm-tuning` |
| Separate pages | [multi-page](multi-page-notes.md) | `feat/multi-page` |
| Google login (Clerk) | [clerk](clerk-notes.md) | `feat/multi-page` |
| New design | [redesign](redesign-notes.md) | `feat/multi-page` |

Each branch builds on the one above it, so the last one holds everything.

## The biggest open items

1. **A real LLM has only been tried in two short text interviews** ([notes](live-llm-notes.md)). Timeout and cost need more data.
2. **The scorer counts keywords.** A list of technical words with no meaning scores 5 of 5.
3. **No call with a person on a real microphone yet.** Calls with a generated voice work.
