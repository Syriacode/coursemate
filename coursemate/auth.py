"""Log in with GitHub: the OAuth 2.0 code flow with state and PKCE, written out by hand.

This says who someone is (GitHub) and whether they may come in (our allow-list).
The GitHub token is used for one question, "who is this?", and then thrown away.
"""

import base64
import hashlib
import os
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from urllib.parse import urlencode

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from starlette.middleware.sessions import SessionMiddleware

LOCAL_USER = "local"  # everybody, when no login is configured
COOKIE = "coursemate_session"
MAX_AGE_SECONDS = 8 * 60 * 60

CurrentUser = Callable[[Request], Awaitable[str]]


@dataclass(frozen=True)
class GitHubLogin:
    client_id: str
    client_secret: str = field(repr=False)  # repr=False: never printed with the object
    allowed: frozenset[str]  # lower-case GitHub usernames
    base_url: str = "http://localhost:8000"
    session_secret: str = field(default_factory=lambda: secrets.token_hex(32), repr=False)
    github_url: str = "https://github.com"
    api_url: str = "https://api.github.com"


def login_from_env() -> GitHubLogin | None:
    """The login settings, None for "no login", or ValueError when the setup is half done."""
    client_id = os.environ.get("GITHUB_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GITHUB_CLIENT_SECRET", "").strip()
    if not client_id and not client_secret:
        return None
    names = os.environ.get("COURSEMATE_ALLOWED_USERS", "").split(",")
    allowed = frozenset(name.strip().lower() for name in names if name.strip())
    missing = [
        name
        for name, value in (
            ("GITHUB_CLIENT_ID", client_id),
            ("GITHUB_CLIENT_SECRET", client_secret),
            ("COURSEMATE_ALLOWED_USERS", allowed),
        )
        if not value
    ]
    if missing:
        raise ValueError(f"GitHub login is only partly set up: {', '.join(missing)} is empty")
    base_url = os.environ.get("COURSEMATE_BASE_URL", "").strip() or GitHubLogin.base_url
    secret = os.environ.get("COURSEMATE_SESSION_SECRET", "").strip() or secrets.token_hex(32)
    return GitHubLogin(client_id, client_secret, allowed, base_url.rstrip("/"), secret)


def pkce_challenge(verifier: str) -> str:
    """PKCE "S256": the SHA-256 of the verifier, in URL-safe base64 without padding."""
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


async def _github_username(
    login: GitHubLogin,
    code: str,
    verifier: str,
    transport: httpx.AsyncBaseTransport | None,
) -> str | None:
    """Arrows 5 and 6: swap the code for a token, then ask who it belongs to. None: failed."""
    try:
        async with httpx.AsyncClient(transport=transport, timeout=10.0) as http:
            answer = await http.post(
                f"{login.github_url}/login/oauth/access_token",
                headers={"Accept": "application/json"},
                data={
                    "client_id": login.client_id,
                    "client_secret": login.client_secret,
                    "code": code,
                    "redirect_uri": f"{login.base_url}/auth/callback",
                    "code_verifier": verifier,
                },
            )
            answer.raise_for_status()
            # a bad code is a 200 with an "error" field and no access_token
            token = answer.json()["access_token"]
            who = await http.get(
                f"{login.api_url}/user",
                headers={"Authorization": f"Bearer {token}", "User-Agent": "coursemate"},
            )
            who.raise_for_status()
            username = who.json()["login"]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return None
    return username if isinstance(username, str) and username else None


def add_login(
    app: FastAPI,
    login: GitHubLogin | None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> CurrentUser:
    """Add the /auth routes and return the function that says who is asking."""
    if login is None:

        async def local_user(request: Request) -> str:
            return LOCAL_USER

        return local_user

    # a signed cookie: the browser can read it but can't change it
    app.add_middleware(
        SessionMiddleware,
        secret_key=login.session_secret,
        session_cookie=COOKIE,
        max_age=MAX_AGE_SECONDS,
        same_site="lax",
        https_only=login.base_url.startswith("https://"),
    )

    @app.get("/auth/login")
    async def start_login(request: Request) -> RedirectResponse:
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        request.session["oauth"] = {"state": state, "verifier": verifier}
        query = urlencode(
            {
                "client_id": login.client_id,
                "redirect_uri": f"{login.base_url}/auth/callback",
                "state": state,
                "code_challenge": pkce_challenge(verifier),
                "code_challenge_method": "S256",
            }
        )  # no "scope": we only need to know who this is
        return RedirectResponse(f"{login.github_url}/login/oauth/authorize?{query}", 303)

    def back(problem: str) -> RedirectResponse:
        return RedirectResponse(f"/?login={problem}", 303)

    @app.get("/auth/callback")
    async def finish_login(
        request: Request, code: str = "", state: str = "", error: str = ""
    ) -> RedirectResponse:
        saved = request.session.pop("oauth", None)  # pop: a state is used once
        # Is this the login that THIS browser started? Bytes: compare_digest rejects non-ASCII str
        if not saved or not secrets.compare_digest(state.encode(), saved["state"].encode()):
            return back("expired")
        if error:
            return back("cancelled" if error == "access_denied" else "failed")
        username = await _github_username(login, code, saved["verifier"], transport)
        if username is None:
            return back("failed")
        request.session.clear()
        if username.lower() not in login.allowed:
            return back("not-allowed")
        request.session["user"] = username
        return RedirectResponse("/", 303)

    @app.post("/auth/logout", status_code=204)
    async def logout(request: Request) -> Response:
        request.session.clear()
        return Response(status_code=204)

    async def current_user(request: Request) -> str:
        user = request.session.get("user")
        # the list is checked every time, so removing a name takes effect at once
        if not user or user.lower() not in login.allowed:
            raise HTTPException(status_code=401, detail="not logged in")
        return user

    return current_user
