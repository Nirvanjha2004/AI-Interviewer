# New design for the frontend

The whole frontend was redesigned and rebuilt from one design file ("Callback product design").
Every page uses the same colours, fonts and spacing, and every button talks to the real backend.

## The look

| Thing | Value |
|---|---|
| Background (paper) | `#F4F2ED` |
| Text (ink) | `#17171B` |
| Accent (signal orange) | `#C43E1A` |
| Good / pass | `#1F7A5C` |
| Interview room (dark) | `#121215` |
| Fonts | Bricolage Grotesque (headings), Inter (text), JetBrains Mono (labels, numbers) |
| Icons | Lucide |

All of these live in `frontend/src/index.css` as CSS variables. Page styles are in `pages/pages.css`.
Animations are plain CSS (no Framer Motion), and they switch off when the computer asks for reduced motion.

## The pages

| Address | What it shows |
|---|---|
| `/` | Landing page: hero, a demo call that plays by itself, how it works, the dark room section, the notebook |
| `/sign-in` | Google (Clerk) or email + password. "Practise as a guest" skips it |
| `/prepare` | Drop a resume file, paste the job post, get the prep sheet, drag questions into the order you want |
| `/interview/:id` | Dark interview room: live transcript, Mute / CC / I'm done / End, Live coach drawer, debrief at the end |
| `/interviews/:id` | **New.** One saved interview's debrief on its own page (copy summary, practise again, delete) |
| `/dashboard` | Stats, score trend, interview table (search, filter, sort, delete), notebook board |
| `/settings` | **New.** Profile, captions setting, export notebook, delete all notes, sign out |

## Drag and drop (dnd-kit)

1. **Resume file** on Prepare: drop a pdf / txt / md file (up to 5 MB).
2. **Question order** on the prep sheet: drag, or use the up/down arrows. The new order is saved with
   `PATCH /api/sessions/{plan_id}/questions` before the call starts, and the interviewer asks in that order.
3. **Notebook board** on the dashboard: drag a note from *Working on* to *Mastered* (or back).
   It saves with the memory edit endpoint (`status: "resolved"` or `"active"`) and writes an audit line.

All three also work with the keyboard: focus the item, press Space, use the arrows, press Space again.

## Backend changes

- `PATCH /api/sessions/{plan_id}/questions`: saves a new question order. Only the plan's owner can do it.
- The memory edit request takes `status`, so a note can be marked mastered and moved back.
- Tests: `backend/tests/test_plan_store.py`, `backend/tests/test_auth.py`.

## Left out on purpose

The design file showed these, but the backend can't do them yet, so the app does not pretend:
interviewer style, thinking-pause slider, editable name, undo after delete, mic level before the call.

## Problems found while checking in the browser

| Problem | Fix |
|---|---|
| A landing heading came out tiny | Two CSS classes had the same name; one was renamed |
| A hidden tooltip made the room page scroll sideways | Tooltip anchored to the right, page clips sideways overflow |
| A hard refresh jumped to another page's scroll position | Scroll position is now kept per address |
| Greeting said "alex.chen" | Shows the first name: "Alex" |
| "No Hire" was coloured green | Verdict colour checks for "no" first |
| Keyboard drag on the notebook never reached the other column | Arrow keys now jump straight to the other column |
| "Active notes" counted strengths too | Only counts things to work on |
| Tab row showed a tiny scrollbar | Base line drawn as a shadow, no overflow |

## Tests

- Frontend: 66 tests (`npx vitest run`), typecheck and build pass.
- Backend: 393 fast tests pass.
- Checked in Chrome: sign up, prepare, reorder, full mock interview, debrief tabs, dashboard,
  notebook drag (keyboard), note drawer, report page, menus, settings, phone width.

## Still open

1. Mouse drag was not tested by automation (keyboard drag was). Try it once by hand.
2. Google login was not tested in the browser; signed-in pages were checked with email + password.
3. `frontend/public/room/` photos are not used any more. Delete them if nobody needs them.
4. ~~The JS bundle is 602 kB~~: done, see below.

## Smaller first download

The first page used to download one 603 kB JavaScript file (184 kB zipped). Now it is 369 kB (118 kB zipped).

| Change | File | What it saves |
|---|---|---|
| Each page except the landing page and 404 is fetched only when it is opened | `src/routes.tsx` (`lazy`) | Prepare, Interview, Dashboard, Report, Settings, Sign in and dnd-kit leave the first download |
| Clerk is fetched only when a Clerk key is set | `src/ClerkRoot.tsx`, `src/main.tsx` | 94 kB never downloads in email + password mode |
| React and the router get their own file | `vite.config.ts` (`manualChunks`) | That file stays cached after a deploy that only changes our code |

Checked with the production build in Chrome: the landing page loads without the Prepare file, and it arrives when you click Practice.
