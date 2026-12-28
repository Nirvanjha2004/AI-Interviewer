# Separate pages for the frontend

Before this, everything was on one long page, and `App.tsx` held every part of the app.
Now each part has its own page, so the interview room can grow (a code editor, a whiteboard) without crowding the rest.

## The pages

| Address | What it shows | File |
|---|---|---|
| `/` | Landing page and "how it works" | `pages/HomePage.tsx` |
| `/prepare` | Resume + job description, then the prep sheet | `pages/PreparePage.tsx` |
| `/interview/:planId` | The interview room, then the debrief when it ends | `pages/InterviewPage.tsx` |
| `/interview` | A freeform call with general questions (no prep sheet) | same |
| `/dashboard` | Past interviews and the coaching notebook (logged in only) | `pages/DashboardPage.tsx` |
| anything else | 404 | `pages/NotFoundPage.tsx` |

All pages are listed in `frontend/src/routes.tsx`. The library is React Router 7.

## How the code is split

- `lib/useInterviewCall.ts`: everything for one live call (socket, mic, speaker, transcript, scores). It came out of `App.tsx` unchanged.
- `lib/session.tsx`: who is logged in. Every page reads it with `useSession()`. The login box lives here too.
- `components/Layout.tsx`: the top bar, the "server is down" banner and the footer, shared by every page.

## Problems found and fixed

| Problem | Example | Fix |
|---|---|---|
| A refresh on the interview page lost the prep sheet | The plan only lived in the browser | `GET /api/sessions/{plan_id}` gives it back |
| A server restart lost every prep sheet | Plans were kept in a Python dict | Saved in SQLite (`data/plans.db`), kept for 7 days |
| Leaving the page mid-call hung up silently | Clicking "Dashboard" during a call | A "Leave the interview?" box first; the browser asks too when the tab closes |
| A test closed the shared app's databases | `test_phase2_accuracy` used `with TestClient(app)` | It makes its own app now |
| On a phone, the nav links were hidden | They were scroll links before, now they are real pages | Links stay visible on small screens |

### Who can reload a prep sheet

A prep sheet holds resume text, so:

- A **logged-in user's** sheet: only that user. Anyone else gets "404 not found", the same as a missing one, so they cannot even tell it exists.
- A **guest's** sheet: anyone with the link. The id is a random UUID, so it cannot be guessed.

## Tests

- Backend: `backend/tests/test_plan_store.py` (save, reload, restart, expiry, owner check).
- Frontend: `frontend/src/__tests__/routes.test.tsx` (each page, refresh, expired sheet, Prepare → room without a second fetch).
- Checked in Chrome: home → prepare → room → refresh → start call → leave box → dashboard.

## Still open

1. **Clerk (Google login)** is the next step. It will replace the email + password login.
2. **Coding playground** inside the interview room comes after that.
3. Past interviews still open inside the dashboard, not on their own `/report/:id` page. Add one when a report needs to be shared by link.
4. The interview socket does not check who owns a plan. Anyone with a logged-in user's plan id could run an interview that writes into that user's notebook. The id is random, so this is low risk, but Clerk is a good moment to close it.
