# First interviews with a real LLM

Model: `gemini-3.5-flash-lite`, through its OpenAI-compatible address. The `gemini-2.5` models are closed to new users.
The interviews were typed, with mock speech. No microphone was involved.

## Settings

In `backend/.env` (never committed):

```
LLM_PROVIDER=openai_compat
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_MODEL=gemini-3.5-flash-lite
LLM_API_KEY=<your key>
LLM_VOICE_FIRST_TOKEN_TIMEOUT_S=2.5
```

## Problems found and fixed

Tests: `backend/tests/test_live_llm_tuning.py`.

| Problem | Example | Fix |
|---|---|---|
| The wait for the first word was too short | 1.2 s: 6 of 10 calls needed a retry or the backup | 2.5 s, changeable in `.env` |
| The AI invented company facts | "We split our time between payments and on-call" | It may only use the job description, else "the hiring team can answer that" |
| The AI promised a follow-up | "The hiring team will be in touch" | Told it is a practice interview |
| Saying goodbye got another question | "That is all from me" | See below |

After the change, 8 of 8 calls needed no retry. The slowest first word took 2.4 s. This is a small sample.

## Ending an interview early

| The candidate says | What happens |
|---|---|
| "Let's end the interview" | Wrap-up and scorecard at once |
| "That's all from me" | "Shall we wrap up here, or would you like to continue?" |
| "That's all we did on caching" | A normal answer |

The goodbye itself is not graded.

## Found by speaking to it

Text tests did not show these, because typing has no mishearing.

- "That is all from me" was heard as "for me", so the goodbye was missed. Both now work.
- "Yes, let's wrap up" was once heard as "Yes, let's wrap". That works too.
- In the middle of the interview the model said "we'll be in touch". The rule now applies to every reply.

## Still open

- Only English phrases like the ones above are understood.
- A longer wait means a longer silence when the model is really down: about 5 seconds before the backup.
- The backup is still the mock model. A second real provider would be better.
- The rule against inventing facts is an instruction to the model, so it can still be broken.
- The model's price is not in `gateway/pricing.py`, so the cost shown is a guess.
- The scorer still counts keywords.
