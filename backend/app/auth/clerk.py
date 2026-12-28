"""Clerk login (Google and others).

The browser gets a short-lived session token (a signed JWT) from Clerk and sends it as
`Authorization: Bearer <token>`. We check the signature with Clerk's public keys, then map
the Clerk user to a Callback user, so history and notebook keep working unchanged.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Optional

import httpx
import jwt

log = logging.getLogger(__name__)

CLERK_API_URL = "https://api.clerk.com/v1"
# Clerk session tokens live for 60 s; allow a little clock drift between machines.
LEEWAY_S = 10


@dataclass(frozen=True)
class ClerkUserInfo:
    email: str
    verified: bool


class ClerkAuth:
    def __init__(
        self,
        secret_key: str,
        authorized_parties: Iterable[str],
        *,
        api_url: str = CLERK_API_URL,
        signing_key_for: Optional[Callable[[str], Any]] = None,
        fetch_user: Optional[Callable[[str], Optional[ClerkUserInfo]]] = None,
    ) -> None:
        self._secret_key = secret_key
        self._api_url = api_url.rstrip("/")
        self.authorized_parties = set(authorized_parties)
        if signing_key_for is None:
            # Clerk's public keys, fetched with the secret key and cached for 5 minutes.
            jwks = jwt.PyJWKClient(
                f"{self._api_url}/jwks",
                headers={"Authorization": f"Bearer {secret_key}"},
                lifespan=300,
                timeout=10,
            )
            signing_key_for = lambda t: jwks.get_signing_key_from_jwt(t).key  # noqa: E731
        self._signing_key_for = signing_key_for
        self._fetch_user = fetch_user or self._fetch_user_from_api

    def verify(self, token: str) -> Optional[str]:
        """The Clerk user id (`sub`) of a valid session token, or None."""
        if not token:
            return None
        try:
            claims = jwt.decode(
                token,
                self._signing_key_for(token),
                algorithms=["RS256"],
                leeway=LEEWAY_S,
                options={"require": ["exp", "iat", "sub"]},
            )
        except (jwt.PyJWTError, ValueError) as exc:
            log.debug("Clerk token refused: %s", exc)
            return None
        # azp names the site that asked for the token. Missing means no browser Origin.
        azp = claims.get("azp")
        if azp and azp not in self.authorized_parties:
            log.info("Clerk token for another site refused: %s", azp)
            return None
        # A session that still has tasks to do (for example choosing an organisation) is not signed in yet.
        if claims.get("sts") == "pending":
            return None
        return str(claims["sub"])

    def user_info(self, clerk_id: str) -> Optional[ClerkUserInfo]:
        return self._fetch_user(clerk_id)

    def _fetch_user_from_api(self, clerk_id: str) -> Optional[ClerkUserInfo]:
        try:
            res = httpx.get(
                f"{self._api_url}/users/{clerk_id}",
                headers={"Authorization": f"Bearer {self._secret_key}"},
                timeout=10,
            )
        except httpx.HTTPError:
            log.warning("Could not reach Clerk to look up a user", exc_info=True)
            return None
        if res.status_code != 200:
            log.warning("Clerk user lookup failed with status %s", res.status_code)
            return None
        body = res.json()
        primary = body.get("primary_email_address_id")
        for item in body.get("email_addresses") or []:
            if item.get("id") == primary:
                status = (item.get("verification") or {}).get("status")
                return ClerkUserInfo(email=item.get("email_address", ""), verified=status == "verified")
        return None


def looks_like_jwt(token: str) -> bool:
    """Clerk tokens are JWTs (three dot-separated parts); our own login tokens have no dots."""
    return token.count(".") == 2
