"""CourseMate with a fake model that answers slowly: no Postgres and no Ollama.

    py -m tests.demo_server [--port 8000] [--login]

A question with the word "car" gets a reply without a citation, so the check fails.
With --login, a fake GitHub on the same server logs you in as "ada", with no question asked.
"""

import argparse
import asyncio
import re
import secrets
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from urllib.parse import parse_qs, urlencode

import uvicorn
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import RedirectResponse

from coursemate.api import create_app
from coursemate.auth import GitHubLogin, pkce_challenge
from coursemate.embeddings import FakeEmbedder
from coursemate.ingest import ingest
from coursemate.llm import Message
from coursemate.store import MemoryStore
from coursemate.streaming import FakeStreamer, StreamEnd, TextDelta

NOTES = Path(__file__).parent.parent / "notes" / "sample"
CITED = (
    "Labs and projects lose 10% per day late, up to three days [1]. "
    "Work submitted after three days is not accepted [1]."
)
UNCITED = "The professor drives a small red car and parks it behind the library every morning."
SECONDS_PER_WORD = 0.08


class SlowStreamer(FakeStreamer):
    async def stream(
        self,
        messages: Sequence[Message],
        *,
        temperature: float = 0.0,
        max_tokens: int = 512,
    ) -> AsyncIterator[TextDelta | StreamEnd]:
        # the last message holds the notes and then the question; look at the question only
        question = messages[-1]["content"].rsplit("Question:\n", 1)[-1]
        reply = UNCITED if re.search(r"\bcar\b", question, re.IGNORECASE) else CITED
        async for event in FakeStreamer([reply]).stream(messages):
            if isinstance(event, TextDelta):
                await asyncio.sleep(SECONDS_PER_WORD)
            yield event


def add_fake_github(app: FastAPI, login: GitHubLogin) -> None:
    """The three things we use of GitHub. It checks the secret and PKCE like the real one."""
    codes: dict[str, str] = {}  # code -> the PKCE challenge it was asked with
    tokens: set[str] = set()

    @app.get("/fake-github/login/oauth/authorize")
    async def authorize(redirect_uri: str, state: str, code_challenge: str) -> RedirectResponse:
        code = secrets.token_urlsafe(16)
        codes[code] = code_challenge
        return RedirectResponse(f"{redirect_uri}?{urlencode({'code': code, 'state': state})}", 303)

    @app.post("/fake-github/login/oauth/access_token")
    async def access_token(request: Request) -> dict[str, str]:
        form = {key: values[0] for key, values in parse_qs((await request.body()).decode()).items()}
        challenge = codes.pop(form.get("code", ""), None)  # a code works once
        if (
            challenge is None
            or form.get("client_secret") != login.client_secret
            or pkce_challenge(form.get("code_verifier", "")) != challenge
        ):
            return {"error": "bad_verification_code"}
        token = secrets.token_urlsafe(16)
        tokens.add(token)
        return {"access_token": token, "token_type": "bearer"}

    @app.get("/fake-github/api/user")
    async def user(authorization: str = Header("")) -> dict[str, str]:
        if authorization.removeprefix("Bearer ") not in tokens:
            raise HTTPException(status_code=401)
        return {"login": "ada"}


def main() -> None:
    parser = argparse.ArgumentParser(description="CourseMate with a fake model.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--login", action="store_true", help="log in with a fake GitHub")
    args = parser.parse_args()

    embedder = FakeEmbedder()
    store = MemoryStore()
    ingest(NOTES, embedder, store)
    login = None
    if args.login:
        github = f"http://127.0.0.1:{args.port}/fake-github"
        login = GitHubLogin(
            client_id="demo",
            client_secret=secrets.token_hex(16),
            allowed=frozenset({"ada"}),
            base_url=f"http://localhost:{args.port}",
            github_url=github,
            api_url=f"{github}/api",
        )
    app = create_app(embedder, store, SlowStreamer(), min_score=0.05, login=login)
    if login:
        add_fake_github(app, login)
    uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
