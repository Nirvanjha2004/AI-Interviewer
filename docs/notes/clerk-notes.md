# Clerk login (Google)

Before this, Callback had its own email + password login. Now, when a Clerk key is set, people sign in through Clerk (Google, or an email code). The old login turns off.

## Setup

| Where | Setting | From |
|---|---|---|
| `frontend/.env` | `VITE_CLERK_PUBLISHABLE_KEY=pk_test_...` | dashboard.clerk.com > API keys |
| `backend/.env` | `CLERK_SECRET_KEY=sk_test_...` | same page |

Both `.env` files are git-ignored. Vite only passes variables that start with `VITE_` to the browser, so the Next.js name `NEXT_PUBLIC_...` does not work here.
For Docker, set `CLERK_PUBLISHABLE_KEY` when running `docker compose up --build`.

Both keys or neither. With only the frontend key, the backend refuses Clerk tokens and everyone is a guest. `GET /health` says `"auth": "clerk"` or `"auth": "password"`, so you can check.

## How a request is checked

1. The browser asks Clerk for a session token. It is a signed JWT that **lives for 60 seconds**, so the frontend gets a fresh one for every request (`authHeaders` in `lib/auth.ts`).
2. The backend checks the signature with Clerk's public keys (fetched with the secret key, cached 5 minutes), the expiry, and `azp`: the site that asked for the token must be ours.
3. The token names a Clerk user (`user_...`). The backend maps it to a Callback user (`usr_...`), so history, notebook and plans keep working unchanged.
4. On the first visit only, the backend asks Clerk for the user's email. After that the link is stored in `users.clerk_id`.

## Old accounts

If an old email + password account has the same email, the first Clerk sign-in **links** to it, and its history and notebook carry over.
This only happens when Clerk says the email is **verified**. Otherwise someone could make a Clerk account with your email and take over your notebook.

## Tests

- Backend: `backend/tests/test_clerk_auth.py`. The tests sign their own tokens, so no network is needed. They cover a wrong key, an expired token, a token for another site, linking, an unverified email and a restart.
- Frontend: `frontend/src/__tests__/clerkSession.test.tsx`, with Clerk mocked. Requests carry Clerk's token, and Log in opens Clerk.
- Checked live: the secret key fetches Clerk's public keys, `/health` says `clerk`, and the Log in button opens Clerk's window with "Continue with Google".
- **Not yet checked:** a full Google sign-in by a person, end to end.

## Still open

1. The secret key was pasted in a chat. It is a test key, but rotate it in the Clerk dashboard before going live.
2. The interview socket still does not check who owns a plan (see [multi-page notes](multi-page-notes.md)).
3. Email + password code stays in the backend for running without Clerk and for the tests. It can be removed once Clerk is the only way.
