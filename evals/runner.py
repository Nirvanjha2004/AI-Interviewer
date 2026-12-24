"""Run the simulated-candidate eval suite.

    python -m evals.runner --suite ci            # Tier 1: fast, mock providers, free
    python -m evals.runner --suite full          # Tier 2: live providers from .env (costs money)
    python -m evals.runner --smoke               # 1-2 personas per category
    python -m evals.runner --fault no-injection-guard   # prove the harness catches a regression

Exit code 0 = every gate passed, 1 = at least one gate failed, 2 = could not run.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import List, Optional

import httpx

import evals  # noqa: F401  (puts backend/ on sys.path)
from evals.faults import FAULTS, apply_fault
from evals.metrics import Scorecard, compute_scorecard
from evals.models import Persona, SessionResult
from evals.report_generator import render_terminal, write_reports
from evals.server import EvalServer, ci_settings
from evals.simulator.candidate_bot import CandidateBot
from evals.simulator.personas import load_personas, smoke_subset

DEFAULT_OUT = Path(__file__).resolve().parent / "out"
MOCK_BANNER = "MOCK PROVIDERS: latency/cost are pipeline estimates, NOT end-to-end numbers."


async def run_suite(
    personas: List[Persona],
    server: EvalServer,
    concurrency: int = 10,
    audio_mode: bool = False,
    speech_synth=None,
    on_done=None,
    max_turns: Optional[int] = None,
) -> List[SessionResult]:
    sem = asyncio.Semaphore(concurrency)
    results: List[Optional[SessionResult]] = [None] * len(personas)

    async with httpx.AsyncClient(timeout=30) as client:

        async def one(i: int, persona: Persona) -> None:
            async with sem:
                extra = {"max_turns": max_turns} if max_turns else {}
                bot = CandidateBot(persona, server.http_base, server.ws_base, client, audio_mode=audio_mode, speech_synth=speech_synth, **extra)
                results[i] = await bot.run()
                if on_done:
                    on_done(results[i])

        await asyncio.gather(*(one(i, p) for i, p in enumerate(personas)))
    return [r for r in results if r is not None]


def _progress(r: SessionResult) -> None:
    status = "ok " if r.completed and not r.error else "ERR"
    print(f"  [{status}] {r.persona.id:<12} {len(r.turns):>2} turns  {r.duration_s:>5.1f}s  {r.error}", flush=True)


def _build_full_server() -> tuple[EvalServer, Optional[str]]:
    from app.config import Settings

    cfg = Settings()
    live = {cfg.stt_provider, cfg.tts_provider, cfg.llm_provider} - {"mock"}
    if not live:
        return EvalServer(cfg), "all providers are mock"
    return EvalServer(cfg), None


async def main_async(args: argparse.Namespace) -> int:
    personas = load_personas(ids=args.personas or None, categories=args.category or None)
    if args.smoke:
        personas = smoke_subset(personas)
    if not personas:
        print("No personas matched.", file=sys.stderr)
        return 2

    if args.suite == "full":
        server, mock_reason = _build_full_server()
        if mock_reason and not args.allow_mock:
            print(
                f"Refusing to run the full suite: {mock_reason}. Configure live STT/LLM/TTS in backend/.env, "
                "or pass --allow-mock to exercise the audio path (numbers will be labelled as mock).",
                file=sys.stderr,
            )
            return 2
        banner = MOCK_BANNER if mock_reason else ""
        audio_mode = True
    else:
        server, banner, audio_mode = EvalServer(ci_settings()), MOCK_BANNER, args.audio

    synth = None
    if audio_mode and args.suite == "full":
        from app.main import build_tts

        tts = build_tts(server.cfg)

        async def synth(text: str) -> bytes:  # noqa: F811 - candidate "speaks" through the configured TTS
            chunks = [c async for c in tts.stream_audio(text)]
            return b"".join(chunks)

    print(f"Running {len(personas)} personas (suite={args.suite}, concurrency={args.concurrency}, fault={args.fault})...", flush=True)
    with apply_fault(args.fault):
        await server.start()
        try:
            results = await run_suite(personas, server, args.concurrency, audio_mode, synth, _progress)
        finally:
            await server.stop()

    card: Scorecard = compute_scorecard(results, suite=args.suite, banner=banner)
    paths = write_reports(card, Path(args.out))
    print()
    print(render_terminal(card))
    print(f"\nReports: {paths['json']} , {paths['markdown']}")
    return 0 if card.passed else 1


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="python -m evals.runner", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--suite", choices=["ci", "full"], default="ci")
    ap.add_argument("--smoke", action="store_true", help="1-2 personas per category")
    ap.add_argument("--personas", nargs="*", help="only these persona ids")
    ap.add_argument("--category", nargs="*", help="only these categories")
    ap.add_argument("--concurrency", type=int, default=40, help="parallel sessions (default: all at once)")
    ap.add_argument("--audio", action="store_true", help="send candidate turns as audio through VAD/STT (ci suite)")
    ap.add_argument("--allow-mock", action="store_true", help="let --suite full run on mock providers (mechanics only)")
    ap.add_argument("--fault", choices=FAULTS, default="none", help="inject a deliberate bug to prove the gate fails")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    return ap.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    return asyncio.run(main_async(parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
