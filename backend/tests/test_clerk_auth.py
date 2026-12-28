"""Clerk (Google login): the browser sends a Clerk session token, the backend checks it.

No network: tests sign their own tokens and stand in for Clerk's user lookup.
"""

from __future__ import annotations

import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.auth.clerk import ClerkAuth, ClerkUserInfo
from app.auth.store import AuthError, AuthStore
from app.config import Settings
from app.main import create_app

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
ORIGIN = "http://localhost:3000"


def token(sub: str = "user_1", key=KEY, azp: str | None = ORIGIN, exp_in: float = 60, **extra) -> str:
    now = int(time.time())
    claims = {"sub": sub, "iat": now, "nbf": now, "exp": now + exp_in, "sid": "sess_1", **extra}
    if azp is not None:
        claims["azp"] = azp
    return jwt.encode(claims, key, algorithm="RS256")


def make_clerk(users: dict[str, ClerkUserInfo] | None = None) -> ClerkAuth:
    users = users if users is not None else {"user_1": ClerkUserInfo(email="alex@example.com", verified=True)}
    lookups: list[str] = []

    def fetch_user(clerk_id: str) -> ClerkUserInfo | None:
        lookups.append(clerk_id)
        return users.get(clerk_id)

    clerk = ClerkAuth(
        secret_key="sk_test_x",
        authorized_parties=[ORIGIN],
        signing_key_for=lambda _token: KEY.public_key(),
        fetch_user=fetch_user,
    )
    clerk.lookups = lookups  # type: ignore[attr-defined]
    return clerk


# ── Token checks ─────────────────────────────────────────────────────────


def test_a_valid_token_gives_the_clerk_user_id():
    assert make_clerk().verify(token()) == "user_1"


@pytest.mark.parametrize(
    "bad",
    [
        token(key=OTHER_KEY),  # signed by someone else
        token(exp_in=-120),  # expired
        token(azp="https://evil.example"),  # minted for another site
        "not.a.jwt",
        "",
    ],
)
def test_bad_tokens_are_refused(bad):
    assert make_clerk().verify(bad) is None


def test_a_token_without_azp_is_accepted():
    # Clerk leaves azp out when the request has no Origin, e.g. from a script.
    assert make_clerk().verify(token(azp=None)) == "user_1"


def test_a_session_with_unfinished_tasks_is_refused():
    assert make_clerk().verify(token(sts="pending")) is None


# ── Linking Clerk users to Callback users ────────────────────────────────


def test_a_new_clerk_user_gets_a_callback_account():
    store = AuthStore(":memory:")
    user = store.link_clerk_user("user_1", "Alex@Example.com", email_verified=True)
    assert user.email == "alex@example.com"
    assert store.user_for_clerk("user_1") == user
    # No password was set, so password login cannot get in.
    assert store.authenticate("alex@example.com", "") is None


def test_an_existing_password_account_is_linked_by_verified_email():
    store = AuthStore(":memory:")
    old = store.create_user("alex@example.com", "longenough1")
    linked = store.link_clerk_user("user_1", "alex@example.com", email_verified=True)
    assert linked.id == old.id  # same id, so history and notebook carry over


def test_an_unverified_email_never_takes_over_an_account():
    store = AuthStore(":memory:")
    store.create_user("alex@example.com", "longenough1")
    with pytest.raises(AuthError):
        store.link_clerk_user("user_evil", "alex@example.com", email_verified=False)


def test_a_second_clerk_user_cannot_claim_a_linked_email():
    store = AuthStore(":memory:")
    store.link_clerk_user("user_1", "alex@example.com", email_verified=True)
    with pytest.raises(AuthError):
        store.link_clerk_user("user_2", "alex@example.com", email_verified=True)


def test_linking_survives_a_restart(tmp_path):
    path = str(tmp_path / "auth.db")
    first = AuthStore(path)
    user = first.link_clerk_user("user_1", "alex@example.com", email_verified=True)
    first.close()
    assert AuthStore(path).user_for_clerk("user_1") == user


# ── Through the API ──────────────────────────────────────────────────────


@pytest.fixture()
def clerk() -> ClerkAuth:
    return make_clerk()


@pytest.fixture()
def client(clerk) -> TestClient:
    return TestClient(create_app(Settings(clerk_secret_key="sk_test_x"), clerk=clerk))


def bearer(t: str) -> dict:
    return {"Authorization": f"Bearer {t}"}


def test_me_works_with_a_clerk_token(client, clerk):
    res = client.get("/api/auth/me", headers=bearer(token()))
    assert res.status_code == 200 and res.json()["email"] == "alex@example.com"
    client.get("/api/auth/me", headers=bearer(token()))
    assert clerk.lookups == ["user_1"]  # Clerk is asked once, then the link is remembered


def test_a_bad_clerk_token_is_a_guest(client):
    assert client.get("/api/auth/me", headers=bearer(token(key=OTHER_KEY))).status_code == 401


def test_password_login_is_off_when_clerk_is_on(client):
    creds = {"email": "a@example.com", "password": "longenough1"}
    assert client.post("/api/auth/signup", json=creds).status_code == 410
    assert client.post("/api/auth/login", json=creds).status_code == 410


def test_clerk_users_own_their_interviews(client):
    sample = {"jd_text": "Backend Engineer. Python, Redis.", "resume_text": "Alex. Python and Redis."}
    made = client.post("/api/sessions/prepare", data=sample, headers=bearer(token())).json()
    assert made["user_id"].startswith("usr_")
    assert client.get(f"/api/sessions/{made['plan_id']}", headers=bearer(token())).status_code == 200
    assert client.get(f"/api/sessions/{made['plan_id']}").status_code == 404


def test_health_says_which_login_is_on(client):
    assert client.get("/health").json()["auth"] == "clerk"
    assert TestClient(create_app()).get("/health").json()["auth"] == "password"
